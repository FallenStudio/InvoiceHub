"""Isolated, synthetic localhost fixture for wave4_native_skins_e2e.mjs. Never uses local config."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from invoice_hub.api.app import create_app
from invoice_hub.monitoring.state import MonitorState
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.targets import target_profile_for
from invoice_hub.targets.companies import company_taxpayer_for


def _xml_doc(number: str, seller: str, buyer: str, amount: str, tax: str, total: str, remark: str = "") -> str:
    remark_xml = f"<Remark>{remark}</Remark>" if remark else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<EInvoice>
  <EInvoiceData>
    <SellerInformation><SellerName>{seller}</SellerName></SellerInformation>
    <BuyerInformation><BuyerName>{buyer}</BuyerName></BuyerInformation>
    <BasicInformation>
      <InvoiceType>增值税专用发票</InvoiceType>
      <BusinessType>标准电子发票</BusinessType>
      <InvoiceNumber>{number}</InvoiceNumber>
      <IssueDate>2026-06-15</IssueDate>
      <TotalAmWithoutTax>{amount}</TotalAmWithoutTax>
      <TotalTaxAm>{tax}</TotalTaxAm>
      <TotalTaxIncludedAmount>{total}</TotalTaxIncludedAmount>
      {remark_xml}
    </BasicInformation>
    <IssuItemInformation>
      <ItemName>*货物*合成材料</ItemName><SpecMod>标准</SpecMod><MeaUnits>套</MeaUnits>
      <Quantity>1</Quantity><UnPrice>{amount}</UnPrice><Amount>{amount}</Amount>
      <TaxRate>0.13</TaxRate><ComTaxAm>{tax}</ComTaxAm><TotalTaxIncludedAmount>{total}</TotalTaxIncludedAmount>
    </IssuItemInformation>
  </EInvoiceData>
</EInvoice>"""


def create_fixture(root: Path) -> tuple[object, str]:
    company = root / "Wave4 测试公司"
    watch = company / "成本发票"
    issued = company / "开具发票"
    vouchers = company / "凭证"
    for folder in (watch, issued, vouchers):
        folder.mkdir(parents=True, exist_ok=True)

    (watch / "25322000000044556601.xml").write_text(
        _xml_doc("25322000000044556601", "甲供材料有限公司", "Wave4 测试公司", "100.00", "13.00", "113.00", "项目名称：旧项目"),
        encoding="utf-8",
    )
    (watch / "25322000000044556602.xml").write_text(
        _xml_doc("25322000000044556602", "乙供设备有限公司", "Wave4 测试公司", "200.00", "26.00", "226.00"),
        encoding="utf-8",
    )
    (issued / "25322000000044556699.xml").write_text(
        _xml_doc("25322000000044556699", "Wave4 测试公司", "丙客户有限公司", "500.00", "65.00", "565.00"),
        encoding="utf-8",
    )

    config = root / "fixture.json"
    config.write_text(
        json.dumps({"watch_dir": "Wave4 测试公司/成本发票", "outbound_invoice_dir": "Wave4 测试公司/开具发票", "runtime_dir": "runtime"}),
        encoding="utf-8",
    )
    BackgroundSyncService.run_background_diagnostics = lambda *args, **kwargs: None

    app = create_app(root, config_path=str(config))
    state = app.state.invoice_hub
    state.repo.create_notification(title="图标同步", message="跨标签页未读测试")
    created = state.companies.create_company(
        {
            "revision": 0,
            "name": "Wave4 测试公司",
            "root_dir": str(company),
            "taxpayer_periods": [{"effective_from": "2026-01", "taxpayer_type": "general"}],
        }
    )
    company_id = created["company"]["id"]

    # Seed one global invoice tag so classic index and workspace tag controls are immediately testable.
    state.company_views.save_invoice_tags(
        {"revision": 0, "tags": [{"name": "待复核", "color": "#2f9d83", "meaning": "需要复核票面"}]}
    )

    profile = target_profile_for(state.config, watch)
    MonitorSynchronizer(
        MonitorState(profile, state.layout.db_path),
        repo=state.repo,
        company_taxpayer=lambda: company_taxpayer_for(state.config, watch),
        company_outbound=lambda: None,
    ).run_sync("E2E", force=True, emit_events=False, notify=False)
    return app, company_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="invoicehub-wave4-") as temporary:
        root = args.root or Path(temporary)
        if any(root.iterdir()):
            parser.error("Fixture root must be an empty temporary directory")
        app, company_id = create_fixture(root)
        print(json.dumps({"company_id": company_id, "port": args.port}), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
