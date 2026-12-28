"""MCP and one-shot Agent calls, using the same local identity and policy."""
from __future__ import annotations

import argparse
import json
import sys

from invoice_hub.mcp.client import GatewayClient
from invoice_hub.mcp.protocol import serve
from invoice_hub.mcp.transport import decode
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.services.agent_store import SOURCES


def _write_json_line(payload: dict) -> None:
    """Emit UTF-8 JSON regardless of Windows cp1252 piped stdout encoding."""
    text = json.dumps(payload, ensure_ascii=False) + "\n"
    buf = getattr(sys.stdout, "buffer", None)
    if buf is not None:
        buf.write(text.encode("utf-8"))
        buf.flush()
    else:
        sys.stdout.write(text)
        sys.stdout.flush()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="invoicehub")
    commands = parser.add_subparsers(dest="command", required=True)
    mcp = commands.add_parser("mcp")
    agent = commands.add_parser("agent")
    sub = agent.add_subparsers(dest="agent_command", required=True)
    call = sub.add_parser("call")
    call.add_argument("tool")
    call.add_argument("--json", default="{}")
    for command in (mcp, call):
        command.add_argument("--source", choices=SOURCES, default="codex")
        command.add_argument("--runtime-dir", default="")
    args = parser.parse_args(argv)
    try:
        client = GatewayClient(args.source, args.runtime_dir)
        if args.command == "mcp":
            serve(sys.stdin.buffer, sys.stdout.buffer, client)
            return 0
        try:
            result = client.call(args.tool, decode(args.json.encode("utf-8")))
            _write_json_line({"ok": True, "result": result})
            return 0
        finally:
            client.close()
    except (ValueError, RecursionError) as exc:
        error = exc if isinstance(exc, AgentError) else AgentError("INVALID_ARGUMENTS", status_code=422)
        # Even startup failure in stdio mode stays protocol-shaped, never a traceback or banner.
        payload = error.payload()
        if args.command == "mcp":
            payload = {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "error", "data": payload}}
        _write_json_line(payload)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
