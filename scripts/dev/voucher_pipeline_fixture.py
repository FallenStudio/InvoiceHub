"""Temporary company for the voucher pipeline browser regression."""
import argparse
import json
import sys
from pathlib import Path

import uvicorn
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services.background_sync import BackgroundSyncService


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "tests"), str(repo)]
    from test_voucher_pipeline import build

    config = args.root / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "empty-watch", "runtime_dir": "runtime"}))
    BackgroundSyncService.run_background_diagnostics = lambda *a, **kw: None
    app = create_app(args.root, config_path=str(config))
    build(app, TestClient(app), args.root)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
