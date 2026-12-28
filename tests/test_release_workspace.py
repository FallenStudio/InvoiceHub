"""Release workspace: verify the delivered fixtures through the production readers."""

import hashlib
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import fitz

from invoice_hub.services.company_payroll import read_payroll
from invoice_hub.services.source_move import period_folder_check
from test_company_views import _company, _sync, app, client  # noqa: F401


def test_synthetic_workspace_roundtrip(tmp_path, app, client):  # noqa: F811
    script = Path(__file__).resolve().parents[1] / "scripts/dev/release_workspace_fixture.py"
    archive = tmp_path / "sample.zip"
    command = [sys.executable, "-B", str(script), "--output", str(archive)]
    subprocess.run(command, check=True)
    original = archive.read_bytes()
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert archive.read_bytes() == original
    root = tmp_path / "synthetic"
    with ZipFile(archive) as z:
        assert z.testzip() is None
        z.extractall(root)
    lines = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    files = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    assert {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and p.name != "SHA256SUMS"} == files
    a, b = root / "虚构购买方测试有限公司", root / "虚构销售方测试有限公司"
    for folder in (a / "成本发票", a / "费用报销", b / "开具发票"):
        _sync(app, folder)
    first = _company(client, a, name=a.name)
    second = _company(client, b, revision=1, name=b.name)
    base = f"/api/v1/companies/{first}"
    same = base + "/same-number?a=cost_invoice_dir&b="
    for query, number, kind in (("expense_reimbursement_dir", "10000000000000000017", "duplicate"),
                                (f"issued_invoice_dir&b_company={second}", "10000000000000000019", "pair")):
        matches = client.get(same + query).json()["matches"]
        assert [(m["number"], m["kind"]) for m in matches] == [(number, kind)]
    url = base + "/directories/cost_invoice_dir/invoices?date_sort=asc&page_size=50"
    pages = [client.get(url + f"&page={i}").json() for i in (1, 2, 3)]
    assert [len(p["items"]) for p in pages] == [50, 50, 2]
    rows = [row for page in pages for row in page["items"]]
    dates = [row["invoice_date"] for row in rows]
    assert dates == sorted(dates) and dates[0][:7] == "2026-07" and dates[-1][:7] == "2026-08"
    unique = {row["invoice_number"]: row for row in rows}
    assert len(unique) == 101
    assert pages[0]["stats"]["filtered"]["total_amount"] == "22939.00"
    for key, expected in (("pretax_amount", 20300), ("tax_amount", 2639), ("amount", 22939)):
        assert sum(Decimal(row[key]) for row in unique.values()) == expected
    bank = client.get(base + "/ledger").json()["bank"]
    assert bank["checks_ok"] and [r["closing"] for r in bank["periods"]] == ["78884.00", "83000.00"]
    tag = client.put("/api/v1/invoice-tags", json={"revision": 0, "tags": [
        {"name": "跨页", "color": "#30a46c", "meaning": ""}]}).json()["tags"][0]["id"]
    selected = {r["invoice_number"]: [tag] for r in (rows[0], rows[-1])}
    assert client.put(base + "/invoice-tags", json={"revision": 0, "changes": selected}).status_code == 200
    filtered = client.get(url + "&tag=" + tag).json()["items"]
    assert {r["invoice_number"] for r in filtered} == set(selected)
    assert period_folder_check(a / "进项抵扣", "input_deduction_dir")["mismatched"] == 1
    assert read_payroll(a, a / "工资社保")["months"][0]["total"] == "1812.53"
    assert client.get(base + "/salary").json()["candidates"][0]["totals"]["net"] == "8880.00"
    with fitz.open(root / "独立样本/双页.pdf") as doc:
        assert len(doc) == 2
    assert all(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest for name, digest in files.items())
