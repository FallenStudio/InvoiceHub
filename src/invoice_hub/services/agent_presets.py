"""Short-lived local receipts for tasks handed from settings to a paired client."""
from __future__ import annotations

import json
import re
import secrets
import threading
import time

from invoice_hub.mcp.presets import INVOICES, MONTH, PRESETS
from invoice_hub.platform.windows import open_preset_client
from invoice_hub.services.agent_policy import AgentError


def _prompt(rid, entry):
    args = json.dumps({"receipt_id": rid, **entry["args"]}, separators=(",", ":"))
    return (f"请仅调用一次 InvoiceHub 的 {entry['tool']}，参数 {args}。"
            "用中文报告摘要，空值为未知。失败时请返回错误码，不重试、不读文件。")


class PresetReceipts:
    def __init__(self, gateway):
        self.gateway = gateway
        self.lock = threading.Lock()
        self.entries = {}

    def prepare(self, agent_id, tool, period=""):
        if not isinstance(tool, str) or tool not in PRESETS or not isinstance(agent_id, str):
            raise AgentError("INVALID_ARGUMENTS", status_code=422)
        if not isinstance(period, str) or (period and (tool != INVOICES or not re.fullmatch(MONTH, period))):
            raise AgentError("INVALID_ARGUMENTS", status_code=422)
        data = self.gateway.store.read()
        agent = data["agents"].get(agent_id)
        if not agent or agent["revoked"]:
            raise AgentError("AGENT_NOT_PAIRED")
        if self.gateway.status != "running":
            raise AgentError("HUB_NOT_RUNNING")
        if agent["target_id"] != self.gateway.state.active_profile.id:
            raise AgentError("SCOPE_DENIED")
        with self.lock:
            now = time.monotonic()
            self.entries = {k: v for k, v in self.entries.items() if v["expires"] > now}
            if len(self.entries) >= 64:
                raise AgentError("AGENT_BUSY", status_code=429)
            rid = secrets.token_hex(16)
            entry = dict(agent_id=agent_id, tool=tool, args={"period": period} if period else {},
                         target=agent["target_id"], expires=now + 900, status="waiting")
            self.entries[rid] = entry
        return {"receipt_id": rid, "expires_in": 900, "prompt": _prompt(rid, entry)}

    def _get(self, rid):
        entry = self.entries.get(rid) if isinstance(rid, str) else None
        if not entry or time.monotonic() >= entry["expires"]:
            if entry:
                del self.entries[rid]
            raise AgentError("PRESET_EXPIRED", status_code=410)
        return entry

    def begin(self, rid, session, tool, args):
        # A code in the copied prompt correlates a result. It cannot grant access or switch scopes.
        with self.lock:
            entry = self._get(rid)
            if (entry["agent_id"], entry["tool"], entry["args"]) != (session["agent_id"], tool, args):
                raise AgentError("SCOPE_DENIED")
            if entry["status"] != "waiting":
                raise AgentError("PRESET_ALREADY_USED", status_code=409)
            entry["status"] = "running"
            return entry

    def finish(self, entry, result, code, revision):
        with self.lock:
            if result is None:
                entry.update(status="failed", error_code=code)
            else:
                # Only the filtered gateway response is eligible. Never accept client-provided output.
                entry.update(status="completed", summary=dict(result["summary"]), revision=revision)

    def _agent(self, data, entry):
        agent = data["agents"].get(entry["agent_id"])
        if not agent or agent["revoked"] or not (agent["target_id"] == entry["target"] == self.gateway.state.active_profile.id):
            raise AgentError("SCOPE_DENIED")
        return agent

    def launch(self, receipt_id):
        data = self.gateway.store.read()
        with self.lock:
            entry = self._get(receipt_id)
            agent = self._agent(data, entry)
            if self.gateway.status != "running":
                raise AgentError("HUB_NOT_RUNNING")
            if entry["status"] != "waiting" or entry.get("launch_requested"):
                raise AgentError("PRESET_ALREADY_USED", status_code=409)
            # Reserve before OS dispatch. A timeout may still open a window. Leave
            # the MCP call available, but never dispatch another window for this receipt.
            entry["launch_requested"] = True
        return {"launch_status": open_preset_client(agent["source"], _prompt(receipt_id, entry))}

    def read(self, receipt_id):
        data = self.gateway.store.read()
        with self.lock:
            entry = self._get(receipt_id)
            self._agent(data, entry)
            if "revision" in entry and data["revision"] != entry["revision"]:
                raise AgentError("STALE_REVISION", status_code=409)
            return {key: entry[key] for key in ("status", "summary", "error_code") if key in entry}
