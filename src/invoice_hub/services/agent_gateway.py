"""Independent L0 gateway. The HTTP origin gate is never used as Agent authentication."""
from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import stat
import threading
import time
from datetime import date
from typing import get_args

from pydantic import ValidationError

from invoice_hub.mcp.tools import EVENT_TYPES, MODELS, MODULES
from invoice_hub.mcp.transport import Channel, encode, verify_peer
from invoice_hub.services.agent_policy import AgentError, Rule, evaluate
from invoice_hub.services.agent_redaction import AgentRedactor
from invoice_hub.services.agent_store import AgentStore, check_path, private_directory, read_private
from invoice_hub.services.errors import StaleInvoiceSelectionError


WAIT_TOOL = "invoicehub.wait_for_events"
AUDIT_TYPES = ("agent.session_opened", "agent.session_closed", "agent.tool_called",
               "agent.prompt_requested", "agent.prompt_resolved")
EVENT_POLL_SECONDS = .2  # Producers include the separate monitor process.


class AgentGateway:
    def __init__(self, state, *, approval_timeout=600):
        self.state = state
        self.store = AgentStore(state.layout.runtime_dir / "local_state" / "agent", state.repo)
        self.approval_timeout = min(600, max(0, approval_timeout))
        self.lock = threading.RLock()
        self.sessions, self.pending, self.pairings = {}, {}, {}
        self.listener, self.thread = None, None
        self.channels, self.workers = set(), set()
        self.stopping = threading.Event()
        self.status = "stopped"
        self.socket_identity = None

    def start(self):
        try:
            private_directory(self.store.root)
            self.store.read()  # Corrupt settings cannot be silently replaced on startup.
            if os.name == "nt":
                from invoice_hub.platform.agent_pipe import PipeListener
                listener = PipeListener(self.store.root)
            else:
                path = self.store.root / "gateway.sock"
                listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                with self.store.write_lock():
                    self._remove_stale_socket(path)
                    listener.bind(str(path))
                    self.socket_identity = path.stat().st_ino
                path.chmod(0o600)
                listener.listen(16)
                listener.settimeout(.2)
            self.listener = listener
            with self.store.write_lock(), self.state.repo.session() as conn:
                # No socket/first pipe instance existed before this startup. A
                # leftover approval has no live waiter and must not remain pending.
                conn.execute("UPDATE tasks SET status='approval_interrupted',completed_at=datetime('now') "
                             "WHERE task_type='agent_approval' AND status='pending_approval'")
            self.status = "running"
            self.thread = threading.Thread(target=self._accept, daemon=True, name="agent-gateway")
            self.thread.start()
        except (OSError, AgentError):
            if 'listener' in locals():
                listener.close()
            self.status = "unavailable"

    def _remove_stale_socket(self, path):
        check_path(path)
        if not path.exists():
            return
        info = path.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise AgentError("UNSAFE_AGENT_PATH")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(.2)
            try:
                probe.connect(str(path))
            except ConnectionRefusedError:
                if path.lstat().st_ino == info.st_ino:
                    path.unlink()
                    return
            # An active or ambiguous endpoint belongs to another lifecycle.
            raise AgentError("AGENT_BUSY")

    def _accept(self):
        while not self.stopping.is_set():
            try:
                connection = self.listener.accept()
                if os.name != "nt":
                    connection, _ = connection
                    connection.settimeout(610)
                try:
                    if os.name == "nt":
                        from invoice_hub.platform.agent_pipe import verify_peer as verify_pipe_peer
                        verify_pipe_peer(connection, server=False)
                    else:
                        verify_peer(connection)
                except (OSError, AgentError):
                    connection.close()
                    continue
                channel = Channel(connection, pipe=os.name == "nt")
                with self.lock:
                    if len(self.channels) >= 16 or self.stopping.is_set():
                        channel.close()
                        continue
                    self.channels.add(channel)
                    worker = threading.Thread(target=self._serve, args=(channel,), daemon=True)
                    self.workers.add(worker)
                    worker.start()
            except TimeoutError:
                continue
            except (OSError, AgentError):
                if self.stopping.is_set():
                    break
                self.status = "unavailable"
                break

    def _serve(self, channel):
        session, subscription = None, None
        try:
            while not self.stopping.is_set():
                message = channel.receive()
                try:
                    if session is None:
                        if set(message) != {"op", "source", "agent_id", "token"} or message["op"] != "open":
                            raise AgentError("AGENT_NOT_PAIRED")
                        session = self.open_session(message["agent_id"], message["token"], message["source"], channel)
                        result = {"session_id": session["id"]}
                    elif message.get("op") == "call" and set(message) == {"op", "tool", "arguments"}:
                        result = self.call(session, message["tool"], message["arguments"])
                    elif message in ({"op": "subscribe_events"}, {"op": "read_events"}) and subscription is None:
                        data = self.store.read()
                        agent = self._agent(session, data)
                        subscribing = message["op"] == "subscribe_events"
                        result = self.call(session, WAIT_TOOL, {
                            "target_id": agent["target_id"], "after_seq": 0, "timeout_seconds": 0,
                        }, subscribe=subscribing, snapshot=not subscribing)
                        if subscribing:
                            subscription, result = result, {}
                    elif message == {"op": "next_event"} and subscription is not None:
                        batch = self._wait_events(subscription, timeout=1, advance=True)
                        result = {"changed": bool(batch["events"])}
                    else:
                        raise AgentError("INVALID_ARGUMENTS", status_code=422)
                    channel.send({"ok": True, "result": result})
                except AgentError as exc:
                    channel.send(exc.payload())
                    if exc.code == "AGENT_NOT_PAIRED":
                        break
        except Exception:
            # Malformed peers and private storage failures must never print a
            # traceback containing business paths to a client or support log.
            pass
        finally:
            if session:
                self.close_session(session)
            channel.close()
            with self.lock:
                self.channels.discard(channel)
                self.workers.discard(threading.current_thread())

    def close(self):
        self.stopping.set()
        with self.lock:
            for session in list(self.sessions.values()):
                session["cancel"].set()
            channels, workers = list(self.channels), list(self.workers)
        for channel in channels:
            channel.close()
        if self.listener:
            self.listener.close()
        if self.thread:
            self.thread.join(2)
        for worker in workers:
            worker.join(2)
        if self.socket_identity is not None and os.name != "nt":
            path = self.store.root / "gateway.sock"
            if path.exists() and path.lstat().st_ino == self.socket_identity:
                path.unlink()
        self.status = "stopped"

    def open_session(self, aid, token, source, channel=None):
        if not isinstance(aid, str) or not re.fullmatch(r"[a-f0-9]{32}", aid) or not isinstance(token, str) or len(token) > 256:
            raise AgentError("AGENT_NOT_PAIRED")
        data = self.store.read()
        agent = data["agents"].get(aid)
        if not agent or agent["revoked"] or agent["source"] != source or not hmac.compare_digest(
                agent["token_hash"], hashlib.sha256(token.encode()).hexdigest()):
            raise AgentError("AGENT_NOT_PAIRED")
        secret = read_private(self.store.root / (aid + ".json"))
        if set(secret) != {"key"} or not isinstance(secret["key"], str) or not re.fullmatch(r"[a-f0-9]{64}", secret["key"]):
            raise AgentError("AGENT_NOT_PAIRED")
        session = {"id": secrets.token_hex(16), "agent_id": aid, "token_hash": agent["token_hash"],
                   "cancel": threading.Event(), "grants": [], "channel": channel,
                   "redactor": AgentRedactor(bytes.fromhex(secret["key"]))}
        with self.lock:
            if len(self.sessions) >= 16:
                raise AgentError("AGENT_BUSY", status_code=503)
            self._audit("agent.session_opened", session)
            self.sessions[session["id"]] = session
        return session

    def close_session(self, session):
        session["cancel"].set()
        with self.lock:
            if self.sessions.pop(session["id"], None) is not None:
                self._audit("agent.session_closed", session)

    def _audit(self, event_type, session, **payload):
        # Only call sites with fixed metadata may write Agent audit rows. In
        # particular neither business results nor raw RPC input belongs here.
        try:
            self.state.repo.append_event(event_type, {
                "agent_id": session["agent_id"], "session_id": session["id"], **payload,
            })
        except sqlite3.Error:
            # An unavailable audit database must not strand a session or mask a
            # terminal error. Log a constant message without exception details.
            logging.getLogger(__name__).warning("Agent activity could not be recorded")

    def activity(self, before_seq, limit):
        rows = self.state.repo.list_agent_activity(before_seq, limit + 1, AUDIT_TYPES)
        return {"items": rows[:limit], "next_before_seq": rows[limit - 1]["seq"] if len(rows) > limit else None}

    def _agent(self, session, data):
        agent = data["agents"].get(session["agent_id"])
        if session["cancel"].is_set() or not agent or agent["revoked"] or agent["token_hash"] != session["token_hash"]:
            raise AgentError("AGENT_NOT_PAIRED")
        return agent

    def begin_pair(self, plan):
        fresh = self.store.preview(plan["action"], plan["args"])
        if fresh != plan or plan["action"] != "pair":
            raise AgentError("STALE_REVISION", status_code=409)
        code = secrets.token_urlsafe(12)
        with self.lock:
            self.pairings = {k: v for k, v in self.pairings.items() if v["expires"] > time.time()}
            if len(self.pairings) >= 16:
                raise AgentError("AGENT_BUSY", status_code=503)
            self.pairings[hashlib.sha256(code.encode()).hexdigest()] = {"plan": plan, "expires": time.time() + 300}
        return {"pair_code": code, "expires_in": 300}

    def confirm_pair(self, code):
        with self.lock:
            pair = self.pairings.pop(hashlib.sha256(str(code).encode()).hexdigest(), None)
        if not pair or pair["expires"] <= time.time():
            raise AgentError("AGENT_NOT_PAIRED")
        try:
            result = self.store.apply(pair["plan"])
        finally:
            self._disconnect_revoked()
        return result

    def apply(self, plan):
        if plan.get("action") == "pair":
            raise AgentError("PAIR_CONFIRM_REQUIRED")
        try:
            result = self.store.apply(plan)
        finally:
            self._disconnect_revoked()
        return result

    def _disconnect_revoked(self):
        data = self.store.read()
        with self.lock:
            for session in list(self.sessions.values()):
                try:
                    self._agent(session, data)
                except AgentError:
                    session["cancel"].set()
                    if session["channel"]:
                        session["channel"].close()

    def simulate(self, aid, context):
        data = self.store.read()
        if aid not in data["agents"] or data["agents"][aid]["revoked"]:
            raise AgentError("AGENT_NOT_PAIRED")
        if set(context) != {"target_id", "company_id", "period", "module", "detail_level"}:
            raise AgentError("INVALID_ARGUMENTS", status_code=422)
        if context["module"] not in set(MODULES.values()):
            raise AgentError("SCOPE_DENIED")
        from invoice_hub.mcp.tools import Arguments
        Arguments.model_validate({k: v for k, v in context.items() if k != "module"})
        if context["target_id"] != data["agents"][aid]["target_id"] or context["target_id"] != self.state.active_profile.id:
            raise AgentError("SCOPE_DENIED")
        self._check_company(context)
        return evaluate(data["rules"], {**context, "agent_id": aid})

    def _check_company(self, context):
        # A company scope must contain the registered active directory. Never trust
        # an Agent-supplied company ID to widen the current TargetProfile.
        if context["company_id"] and not self.state.companies.get_company(context["company_id"])["company"].get("monitored"):
            raise AgentError("SCOPE_DENIED")

    def approvals(self):
        with self.lock:
            return [self.state.repo.get_task(rid) for rid in self.pending]

    def resolve(self, rid, choice):
        if choice not in {"once", "session", "hour", "always", "deny"}:
            raise AgentError("INVALID_ARGUMENTS", status_code=422)
        with self.lock:
            pending = self.pending.get(rid)
            if not pending or pending["choice"] or time.monotonic() >= pending["deadline"]:
                raise AgentError("APPROVAL_TIMEOUT", request_id=rid, status_code=409)
            pending["choice"] = choice
            pending["event"].set()
        return {"request_id": rid, "choice": choice}

    def _ask(self, session, context, decision):
        with self.lock:
            if len(self.pending) >= 16:
                raise AgentError("AGENT_BUSY", status_code=503)
            rid = secrets.token_hex(16)
            pending = {"event": threading.Event(), "choice": None, "deadline": time.monotonic() + self.approval_timeout}
            # Only scope and tool name enter the durable task, never raw arguments
            # or ticket text. Publish the pending ID after its receipt exists.
            self.state.repo.create_task(rid, "agent_approval", "pending_approval", context)
            self.pending[rid] = pending
            self._audit("agent.prompt_requested", session, request_id=rid, tool=context["tool"])
        status = "SERVICE_UNAVAILABLE"
        try:
            while not pending["event"].wait(min(.1, max(0, pending["deadline"] - time.monotonic()))):
                self._agent(session, self.store.read())
                if time.monotonic() >= pending["deadline"]:
                    raise AgentError("APPROVAL_TIMEOUT", request_id=rid)
            self._agent(session, self.store.read())
            choice = pending["choice"]
            if choice == "deny":
                raise AgentError("APPROVAL_DENIED", request_id=rid)
            rule = Rule(**{k: context[k] for k in ("agent_id", "target_id", "company_id", "period", "module", "detail_level")},
                        action="allow", denied_fields=decision["denied_fields"], max_rows=decision["max_rows"], daily_calls=decision["daily_calls"]).model_dump()
            if choice in {"hour", "always"}:
                if choice == "hour":
                    rule["expires_at"] = int(time.time()) + 3600
                with self.store.write_lock():
                    data = self.store.read()
                    self._agent(session, data)
                    # A deny added while the user was deciding must still win.
                    if evaluate(data["rules"], context)["action"] == "deny":
                        raise AgentError("SCOPE_DENIED")
                    data["rules"].append(rule)
                    self.store.save(data, data["revision"])
            elif choice == "session":
                session["grants"].append(rule)
            self.state.repo.update_task(rid, "approved", {"choice": choice}, completed=True)
            status = "APPROVED"
            return rule
        except AgentError as exc:
            status = exc.code
            self.state.repo.update_task(rid, exc.code.lower(), completed=True)
            raise
        finally:
            with self.lock:
                self.pending.pop(rid, None)
            self._audit("agent.prompt_resolved", session, request_id=rid, tool=context["tool"],
                        status_code=status, choice=pending["choice"])

    def _usage(self, aid, limit):
        with self.store.write_lock():
            raw = self.state.repo.get_setting("agent_usage.v1")
            data = json.loads(raw) if raw else {}
            today = date.today().isoformat()
            if data.get("date") != today:
                data = {"date": today, "counts": {}}
            count = data["counts"].get(aid, 0)
            if count >= limit:
                raise AgentError("AGENT_LIMIT_EXCEEDED")
            data["counts"][aid] = count + 1
            self.state.repo.set_json_setting("agent_usage.v1", data)

    def call(self, session, tool, arguments, *, subscribe=False, snapshot=False):
        started = time.monotonic()
        audit = {"tool": tool if isinstance(tool, str) and tool in MODELS else "unknown",
                 "argument_summary": {}}
        status = "OK"
        try:
            return self._call(session, tool, arguments, audit, subscribe, snapshot)
        except AgentError as exc:
            status = exc.code
            raise
        finally:
            self._audit("agent.tool_called", session, **audit, status_code=status,
                        duration_ms=int((time.monotonic() - started) * 1000))

    def _call(self, session, tool, arguments, audit, subscribe, snapshot):
        try:
            if not isinstance(tool, str) or tool not in MODELS:
                raise AgentError("SCOPE_DENIED")
            args = MODELS[tool].model_validate(arguments).model_dump()
            audit["detail_level"] = args["detail_level"]
            # Use schema field names only, including for nested/user-authored content.
            audit["argument_summary"] = {"fields": sorted(arguments)}
            data = self.store.read()
            agent = self._agent(session, data)
            context = {k: args[k] for k in ("target_id", "company_id", "period", "detail_level")}
            context.update(agent_id=session["agent_id"], module=MODULES[tool], tool=tool)
            if agent["target_id"] != args["target_id"]:
                raise AgentError("SCOPE_DENIED")
            if tool == WAIT_TOOL and args["company_id"]:
                raise AgentError("SCOPE_DENIED")
            self._check_company(args)
            if args["period"] and tool != "invoicehub.list_invoices":
                raise AgentError("SCOPE_DENIED")
            decision = evaluate(data["rules"], context)
            if decision["action"] == "deny":
                raise AgentError("SCOPE_DENIED")
            if decision["action"] == "ask":
                granted = evaluate(session["grants"], context)
                if granted["action"] != "allow":
                    self._ask(session, context, decision)
            # Approval can take minutes. Re-read restrictions before dispatch, and
            # fail closed if any policy revision changes while the service runs.
            data = self.store.read()
            self._agent(session, data)
            current = evaluate(data["rules"], context)
            if current["action"] == "deny":
                raise AgentError("SCOPE_DENIED")
            if current["action"] == "ask" and decision["action"] == "allow":
                raise AgentError("STALE_REVISION", status_code=409)
            decision["denied_fields"] = sorted(set(decision["denied_fields"]) | set(current["denied_fields"]))
            for key in ("max_rows", "daily_calls"):
                decision[key] = min(decision[key], current[key])
            for key in ("page_size", "limit"):
                if args.get(key, 0) > decision["max_rows"]:
                    raise AgentError("AGENT_LIMIT_EXCEEDED")
            self._usage(session["agent_id"], decision["daily_calls"])
            if tool == WAIT_TOOL:
                scope = {"session": session, "context": context, "revision": data["revision"],
                         "rule_decision": current, "limit": decision["max_rows"],
                         "after_seq": args["after_seq"], "types": tuple(args["types"]) or get_args(EVENT_TYPES)}
                denied = set(decision["denied_fields"])
                if subscribe:
                    # A notification leaks occurrence even without a body. Only
                    # allow subscriptions if policy permits the event headers.
                    if denied.intersection({"events", "seq", "event_type", "ts"}):
                        raise AgentError("SCOPE_DENIED")
                    with self.state._lock:
                        self._check_event_scope(scope)
                        scope["after_seq"] = self.state.repo.event_bounds()["max_seq"]
                    return scope
                result = self._wait_events(scope, args["timeout_seconds"], newest=snapshot)
                if args["detail_level"] == "summary_only":
                    events = result.pop("events")
                    if "events" not in denied:
                        result["event_count"] = len(events)
                else:
                    result["events"] = [{key: value for key, value in row.items() if key not in denied}
                                        for row in result["events"]]
                return {key: value for key, value in result.items() if key not in denied}
            with self.state._lock:
                if self.state.active_profile.id != args["target_id"]:
                    raise AgentError("SCOPE_DENIED")
                self._check_company(args)
                latest = self.store.read()
                self._agent(session, latest)
                if latest["revision"] != data["revision"]:
                    raise AgentError("STALE_REVISION", status_code=409)
                result = self._dispatch(tool, args, session)
                if self.state.active_profile.id != args["target_id"]:
                    raise AgentError("STALE_REVISION", status_code=409)
                latest = self.store.read()
                self._agent(session, latest)
                if latest["revision"] != data["revision"]:
                    raise AgentError("STALE_REVISION", status_code=409)
            self._bounded(result, decision["max_rows"])
            result = session["redactor"].filter(result, args["detail_level"], decision["denied_fields"])
            if len(encode(result)) > 2 * 1024 * 1024:
                raise AgentError("RESPONSE_TOO_LARGE", status_code=413)
            return result
        except AgentError:
            raise
        except ValidationError:
            raise AgentError("INVALID_ARGUMENTS", status_code=422) from None
        except KeyError:
            raise AgentError("NOT_FOUND", status_code=404) from None
        except StaleInvoiceSelectionError:
            raise AgentError("STALE_REVISION", status_code=409) from None
        except Exception:
            # Service exceptions may contain private filesystem paths; never send their text to an Agent.
            raise AgentError("SERVICE_UNAVAILABLE", status_code=409) from None

    def _check_event_scope(self, scope):
        data = self.store.read()
        agent = self._agent(scope["session"], data)
        context = scope["context"]
        if agent["target_id"] != context["target_id"] or self.state.active_profile.id != context["target_id"]:
            raise AgentError("SCOPE_DENIED")
        if data["revision"] != scope["revision"] or evaluate(data["rules"], context) != scope["rule_decision"]:
            raise AgentError("STALE_REVISION", status_code=409)

    def _wait_events(self, scope, timeout, *, newest=False, advance=False):
        deadline = time.monotonic() + timeout
        cursor = scope["after_seq"]
        while True:
            # The monitor commits independently. Never hold the application lock
            # while sleeping, and recheck policy before releasing headers.
            with self.state._lock:
                self._check_event_scope(scope)
                high_water = self.state.repo.event_bounds()["max_seq"]
                events = self.state.repo.scoped_event_headers(
                    cursor, scope["context"]["target_id"], scope["types"], 1 if newest else scope["limit"], newest=newest,
                )
                # Only a fully empty filtered query can advance past unrelated
                # events. The public cursor never exposes an unrelated row.
                cursor = events[-1]["seq"] if events else max(cursor, high_water)
                if advance:
                    scope["after_seq"] = cursor
                self._check_event_scope(scope)
            remaining = deadline - time.monotonic()
            if events or remaining <= 0:
                return {"events": events, "next_seq": cursor if events else scope["after_seq"],
                        "timed_out": not events}
            scope["session"]["cancel"].wait(min(remaining, EVENT_POLL_SECONDS))

    @classmethod
    def _bounded(cls, value, limit):
        if isinstance(value, list):
            if len(value) > limit:
                raise AgentError("AGENT_LIMIT_EXCEEDED")
            for item in value:
                cls._bounded(item, limit)
        elif isinstance(value, dict):
            for item in value.values():
                cls._bounded(item, limit)

    def _dispatch(self, tool, args, session):
        state = self.state
        name = tool.removeprefix("invoicehub.")
        if name == "health":
            return state.health()
        if name == "list_invoices":
            filters = {k: args[k] for k in ("page", "page_size", "keyword", "search_scope")}
            if args["period"]:
                year, month = map(int, args["period"].split("-"))
                filters.update(date_from=f"{year:04d}-{month:02d}-01", date_to=f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]}")
            return state.company_views.active_project_fields(state.invoices.list_invoices(filters))
        if name == "invoice_detail":
            return state.invoices.invoice_detail(args["invoice_key"])
        if name == "selection_summary":
            items = [{**item, "source_path": session["redactor"].restore_path(item["source_path"])} for item in args["items"]]
            return state.selection.invoice_selection_summary({"target_id": args["target_id"], "items": items})
        if name == "cost_view":
            return state.costs.cost_view(args["view"], args["page"], args["page_size"], args["revision"])
        if name == "consistency_report":
            return state.invoices.consistency_report(only_mismatch=args["only_mismatch"])
        if name == "document_preview":
            if args["kind"] == "inbound":
                return state.documents.document_inbound_preview(args["invoice_number"])
            return state.documents.document_outbound_preview(args["invoice_number"])
        if name == "business_dossier":
            return state.dossier.business_dossier()
        if name == "bookkeeping_state":
            return state.bookkeeping.bookkeeping_state()
        if name == "vouchers":
            return state.bookkeeping.bookkeeping_vouchers(status=args["status"], tier=args["tier"])
        if name == "accounts":
            return state.bookkeeping.bookkeeping_accounts(query=args["q"], limit=args["limit"])
        if name == "mapping_rules_preview":
            return state.bookkeeping.preview_mapping_rule(args["candidate"])
        if name == "bridge_status":
            return state.monitor.bridge_status()
        task = state.get_task(args["task_id"])
        detail = task["detail"]
        if detail.get("target_id") != args["target_id"] or (task["task_type"] == "agent_approval" and detail.get("agent_id") != session["agent_id"]):
            raise AgentError("SCOPE_DENIED")
        return task
