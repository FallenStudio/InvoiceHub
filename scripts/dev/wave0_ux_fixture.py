"""Isolated, synthetic localhost fixture for wave0_ux_e2e.mjs. Never uses local config."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import fitz
import uvicorn

from invoice_hub.api.app import create_app
from invoice_hub.monitoring.state import MonitorState
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.targets import target_profile_for
from invoice_hub.targets.companies import company_taxpayer_for


def _install_synthetic_trash(root: Path) -> None:
    """Redirect native trash calls in this isolated E2E server into a temp bin inside root."""
    import invoice_hub.services.company_folders as company_folders_svc
    import invoice_hub.services.invoice_trash as invoice_trash_svc
    import invoice_hub.services.workspace_files as workspace_files_svc

    trash_bin = root / ".synthetic-trash"
    trash_bin.mkdir(parents=True, exist_ok=True)
    counter = {"seq": 0}

    def fake_move_to_trash(path: Path) -> Path:
        counter["seq"] += 1
        dest = trash_bin / f"{counter['seq']}_{path.name}"
        path.rename(dest)
        return dest

    workspace_files_svc.move_to_trash = fake_move_to_trash
    invoice_trash_svc.move_to_trash = fake_move_to_trash
    company_folders_svc.move_to_trash = fake_move_to_trash


def create_fixture(root: Path):
    company = root / "UX 合成公司"
    watch = company / "成本发票"
    payroll = company / "工资社保"
    watch.mkdir(parents=True)
    payroll.mkdir(parents=True)

    xml = """<?xml version="1.0" encoding="UTF-8"?>
<EInvoice><Header><InvoiceNumber>25322000000043426001</InvoiceNumber><IssueDate>2026-12-01</IssueDate>
<SellerName>合成供应方甲</SellerName><BuyerName>UX 合成公司</BuyerName>
<TotalAmWithoutTax>100.00</TotalAmWithoutTax><TotalTaxAm>13.00</TotalTaxAm>
<TotalTaxIncludedAmount>113.00</TotalTaxIncludedAmount></Header>
<IssuItemInformation><ItemName>*材料*合成钢材</ItemName><SpecMod>12E</SpecMod><MeaUnits>吨</MeaUnits>
<Quantity>1</Quantity><UnPrice>100.00</UnPrice><Amount>100.00</Amount><TaxRate>0.13</TaxRate><ComTaxAm>13.00</ComTaxAm>
<TotalTaxIncludedAmount>113.00</TotalTaxIncludedAmount></IssuItemInformation></EInvoice>"""
    (watch / "25322000000043426001.xml").write_text(xml, encoding="utf-8")

    pdf = fitz.open()
    for page_no in (1, 2):
        page = pdf.new_page(width=595, height=420)
        page.insert_text((48, 72), f"Synthetic Invoice Page {page_no} / 25322000000043426002", fontsize=14)
    pdf.save(watch / "25322000000043426002.pdf")
    pdf.close()

    (payroll / "待测试文件.txt").write_text("synthetic workspace file for undo snackbar\n", encoding="utf-8")

    config = root / "fixture.json"
    config.write_text(json.dumps({"watch_dir": "UX 合成公司/成本发票", "runtime_dir": "runtime"}), encoding="utf-8")
    BackgroundSyncService.run_background_diagnostics = lambda *args, **kwargs: None
    _install_synthetic_trash(root)

    app = create_app(root, config_path=str(config))
    state = app.state.invoice_hub
    created = state.companies.create_company(
        {
            "revision": 0,
            "name": "UX 合成公司",
            "root_dir": str(company),
            "taxpayer_periods": [{"effective_from": "2026-01", "taxpayer_type": "general"}],
        }
    )
    company_id = created["company"]["id"]

    profile = target_profile_for(state.config, watch)
    MonitorSynchronizer(
        MonitorState(profile, state.layout.db_path),
        repo=state.repo,
        company_taxpayer=lambda: company_taxpayer_for(state.config, watch),
        company_outbound=lambda: None,
    ).run_sync("E2E", force=True, emit_events=False, notify=False)

    state.repo.create_notification(title="监控已发现新发票", message="合成目录已完成初次读取", category="info")
    state.repo.create_notification(title="增量同步提示", message="发现 2 条合成发票记录", category="info")
    return app, company_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="invoicehub-wave0-ux-") as temporary:
        root = args.root or Path(temporary)
        if any(root.iterdir()):
            parser.error("Fixture root must be an empty temporary directory")
        app, company_id = create_fixture(root)
        print(json.dumps({"company_id": company_id, "port": args.port}), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
