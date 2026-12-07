"""Thin local client: no AppState construction, background launch, or write retry."""
from __future__ import annotations

import os
from pathlib import Path

from invoice_hub.mcp.transport import connect
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.services.agent_store import SOURCES, read_private


def agent_directory(runtime_dir: str = "") -> Path:
    if runtime_dir:
        return Path(runtime_dir).absolute() / "local_state" / "agent"
    from invoice_hub.targets import load_config
    root = Path(os.environ.get("INVOICE_HUB_ROOT") or Path(__file__).resolve().parents[3]).resolve()
    config = Path(os.environ.get("INVOICE_HUB_CONFIG") or root / "config" / "app.local.json")
    if not config.is_file():
        raise AgentError("HUB_NOT_RUNNING", status_code=503)
    return load_config(root, str(config)).runtime_dir / "local_state" / "agent"


class GatewayClient:
    def __init__(self, source="codex", runtime_dir=""):
        if source not in SOURCES:
            raise AgentError("AGENT_NOT_PAIRED")
        self.runtime_dir, self.source, self.channel = runtime_dir, source, None

    def _request(self, payload):
        self.channel.send(payload)
        result = self.channel.receive()
        if not result.get("ok"):
            error = result.get("error") or {}
            raise AgentError(error.get("code", "HUB_NOT_RUNNING"), request_id=error.get("request_id", ""))
        return result["result"]

    def call(self, tool, arguments):
        try:
            if self.channel is None:
                # Connect first so a stopped application reports HUB_NOT_RUNNING even
                # before pairing. Do not instantiate the application to discover it.
                root = agent_directory(self.runtime_dir)
                self.channel = connect(root)
                try:
                    credentials = read_private(root / (self.source + ".json"))
                    if set(credentials) != {"agent_id", "token"}:
                        raise AgentError("AGENT_NOT_PAIRED")
                except (OSError, TypeError, ValueError):
                    self.close()
                    raise AgentError("AGENT_NOT_PAIRED") from None
                self._request({"op": "open", "source": self.source, **credentials})
            return self._request({"op": "call", "tool": tool, "arguments": arguments})
        except AgentError as exc:
            if exc.code in {"AGENT_NOT_PAIRED", "HUB_NOT_RUNNING"}:
                self.close()
            raise
        except (OSError, EOFError, ValueError, KeyError):
            self.close()
            raise AgentError("HUB_NOT_RUNNING", status_code=503) from None

    def close(self):
        if self.channel:
            self.channel.close()
            self.channel = None
