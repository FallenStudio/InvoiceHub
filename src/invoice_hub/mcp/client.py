"""Thin local client: no AppState construction, background launch, or write retry."""
from __future__ import annotations

import os
import re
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
        self.connected_generation = None

    def generation(self):
        try:
            path = agent_directory(self.runtime_dir) / "generation.json"
            value = read_private(path).get("generation")
            return value if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value) else None
        except (OSError, ValueError):
            return None

    def live_tools(self):
        # Discovery must not occupy one of the limited sessions while the client
        # sits idle. Only an authenticated gateway can supply an updated schema.
        if self.generation() is None:
            return None
        probe = GatewayClient(self.source, self.runtime_dir)
        try:
            return probe._exchange({"op": "catalogue"})["tools"]
        except (AgentError, KeyError):
            return None
        finally:
            probe.close()

    def _request(self, payload):
        self.channel.send(payload)
        result = self.channel.receive()
        if not result.get("ok"):
            error = result.get("error") or {}
            raise AgentError(error.get("code", "HUB_NOT_RUNNING"), request_id=error.get("request_id", ""))
        return result["result"]

    def _exchange(self, message):
        try:
            # Reconnect before dispatch only. A broken response may have followed
            # a successful call or approval, so never replay a sent request.
            generation = self.generation()
            if self.channel is not None and self.connected_generation != generation:
                self.close()
            if self.channel is not None and generation and message["op"] == "call":
                # An idle socket may already have timed out on the server. Only
                # the side-effect-free probe can be discarded before first send.
                try:
                    self._request({"op": "ping"})
                except (OSError, EOFError):
                    self.close()
            if self.channel is None:
                self.connected_generation = generation
                # Open the channel first so a stopped Hub reports HUB_NOT_RUNNING.
                root = agent_directory(self.runtime_dir)
                # A client sandbox can allow stdio discovery while denying the local
                # socket or pipe. Report that separately from a stopped Hub or a bad token.
                try:
                    self.channel = connect(root)
                except PermissionError:
                    raise AgentError("HUB_ACCESS_DENIED") from None
                try:
                    credentials = read_private(root / (self.source + ".json"))
                    if set(credentials) != {"agent_id", "token"}:
                        raise AgentError("AGENT_NOT_PAIRED")
                except (OSError, TypeError, ValueError):
                    raise AgentError("AGENT_NOT_PAIRED") from None
                self._request({"op": "open", "source": self.source, **credentials})
            return self._request(message)
        except AgentError as exc:
            if exc.code in {"AGENT_NOT_PAIRED", "HUB_NOT_RUNNING"}:
                self.close()
            raise
        except (OSError, EOFError, ValueError, KeyError):
            self.close()
            raise AgentError("HUB_NOT_RUNNING", status_code=503) from None

    def call(self, tool, arguments):
        return self._exchange({"op": "call", "tool": tool, "arguments": arguments})

    def read_events(self):
        return self._exchange({"op": "read_events"})

    def subscribe_events(self):
        # A second paired session keeps the primary MCP channel free for tools.
        subscription = GatewayClient(self.source, self.runtime_dir)
        try:
            subscription._exchange({"op": "subscribe_events"})
        except AgentError:
            subscription.close()
            raise
        return subscription

    def next_event(self):
        return self._exchange({"op": "next_event"})["changed"]

    def close(self):
        if self.channel:
            self.channel.close()
            self.channel = None
