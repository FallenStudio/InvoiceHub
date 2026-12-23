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
    from test_bank_workpaper import ROWS_JULY, statement_text, write_statement_pdf
    from test_voucher_pipeline import build

    config = args.root / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "empty-watch", "runtime_dir": "runtime"}))
    BackgroundSyncService.run_background_diagnostics = lambda *a, **kw: None
    app = create_app(args.root, config_path=str(config))
    root, _ = build(app, TestClient(app), args.root)
    # 第二笔同供应商付款供导出后检查科目建议。余额接续合成对账单末行。
    extra = list(ROWS_JULY[2])
    extra[0:2] = [6, "260721"]
    extra[5:9] = ["600.00", "", "78,284.00", "100000006"]
    write_statement_pdf(root / "银行流水/对账单/7月.pdf", statement_text([*ROWS_JULY, extra]))
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
