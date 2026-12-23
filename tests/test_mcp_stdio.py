import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from invoice_hub.mcp.protocol import serve
from invoice_hub.mcp.tools import catalogue
from invoice_hub.mcp.transport import MAX_FRAME
from invoice_hub.services.agent_policy import AgentError
from invoice_hub.version import PRODUCT_VERSION
from test_agent_gateway import hub, pair  # noqa: F401 -- shared isolated running hub fixture

ROOT = Path(__file__).resolve().parents[1]


def messages(*requests):
    return b"".join(json.dumps(value, ensure_ascii=False).encode() + b"\n" for value in requests)


def initialize():
    return [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-11-25", "clientInfo": {"name": "spoofed-display-name", "version": "test"}, "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]


class Offline:
    closed = False
    def call(self, tool, args):
        raise AgentError("HUB_NOT_RUNNING")
    def close(self):
        self.closed = True


def test_protocol_handshake_catalogue_unknown_methods_and_closed_tools():
    client, output = Offline(), io.BytesIO()
    serve(io.BytesIO(messages(*initialize(), {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "invoicehub.health", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read"})), output, client)
    result = [json.loads(line) for line in output.getvalue().splitlines()]
    assert result[0]["result"]["protocolVersion"] == "2025-11-25"
    assert result[0]["result"]["serverInfo"]["version"] == PRODUCT_VERSION
    tools = result[1]["result"]["tools"]
    assert tools == catalogue() and len(tools) == 24
    assert all(item["annotations"]["readOnlyHint"] for item in tools if not item["name"].endswith(("propose_tax_insight", "propose_tax_note")))
    assert all(not item["annotations"]["readOnlyHint"] for item in tools if item["name"].endswith(("propose_tax_insight", "propose_tax_note")))
    assert result[2]["result"]["isError"]
    assert result[2]["result"]["structuredContent"]["error"]["code"] == "HUB_NOT_RUNNING"
    assert result[3]["error"]["code"] == -32602 and client.closed


@pytest.mark.parametrize("frame", [b"not json\n", b'{"id":1,"id":2}\n', b"[]\n", b'{"x":NaN}\n', b"x" * (MAX_FRAME + 1)])
def test_bounded_invalid_frames_produce_only_jsonrpc_errors(frame):
    output = io.BytesIO()
    serve(io.BytesIO(frame), output, Offline())
    assert json.loads(output.getvalue())["error"]["code"] == -32700


def test_real_stdio_and_one_shot_share_gateway_and_cwd_independent_paths(hub, tmp_path):  # noqa: F811 -- imported pytest fixture
    gateway, _, state = hub
    pair(gateway)
    args = {"target_id": state.active_profile.id, "detail_level": "full"}
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "INVOICE_HUB_ROOT": str(state.config.root_dir),
           "INVOICE_HUB_CONFIG": str(state.config.config_path)}
    request = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "invoicehub.health", "arguments": args}}
    for extra in ([], ["--runtime-dir", str(state.layout.runtime_dir)]):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/tools/invoicehub.py"), "mcp", "--source", "codex", *extra],
            input=messages(*initialize(), request), capture_output=True, cwd=tmp_path, env=env, timeout=10)
        assert result.returncode == 0 and not result.stderr, result.stderr.decode()
        frames = [json.loads(line) for line in result.stdout.splitlines()]
        assert frames[-1]["result"]["structuredContent"] == state.health()
    result = subprocess.run([sys.executable, "-m", "invoice_hub.cli", "agent", "call", "invoicehub.health", "--json", json.dumps(args)],
        capture_output=True, cwd=tmp_path, env=env, timeout=10)
    assert result.returncode == 0 and json.loads(result.stdout)["result"] == state.health()


def test_stopped_app_never_launches_or_creates_configuration(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "INVOICE_HUB_ROOT": str(tmp_path),
           "INVOICE_HUB_CONFIG": str(tmp_path / "missing.json")}
    request = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "invoicehub.health", "arguments": {}}}
    start = time.monotonic()
    result = subprocess.run([sys.executable, "-m", "invoice_hub.cli", "mcp"], input=messages(*initialize(), request),
        capture_output=True, cwd=tmp_path, env=env, timeout=5)
    frames = [json.loads(line) for line in result.stdout.splitlines()]
    assert result.returncode == 0 and time.monotonic() - start < 3
    assert frames[-1]["result"]["structuredContent"]["error"]["code"] == "HUB_NOT_RUNNING"
    assert not list(tmp_path.iterdir())
