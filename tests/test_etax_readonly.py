"""Synthetic e-tax evidence, real FastAPI wiring and local projections."""
import json
import os
import socket

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services import etax_readonly as et
from test_company_deduction import row, write_list
from test_company_salary import confirmation, workbook
from test_company_views import _company, _sync, _tree
from test_summary_and_costs import _xml_invoice
from test_tax_kb import doc
from test_workspace_p2 import _assumption

SUBJECT = {"subject_fingerprint": "a" * 64}
MONTH = "2026-06"
NUMBER = "10000000000000000001"
PREVIEW = "writeback/preview"
CONFIRM = "writeback/confirm"
COMPARE = "reconcile/prefiling"


def examples():
    totals = {"amount": "100.00", "tax": "13", "count": "1"}
    export = {"sha256": "b"*64, "format": "xlsx", "rows": "1"}
    return {
        "taxpayer_profile": dict(period=MONTH, taxpayer_type="general", tax_types=["增值税"], qualifications=[],
                                 credit_grade="B", filing_window=None, todos=[dict(item="待核对", period=MONTH, deadline=None)]),
        "issued_overview": dict(period=MONTH, blue=totals, red=dict(count=None, tax=None), exports=[export]),
        "abnormal_invoices": [dict(period=MONTH, invoice_number=NUMBER, invoice_date="2026-06-30",
                                   seller_hash="c"*64, amount="100", tax="13", reason="合成风险")],
        "deduction_overview": dict(period=MONTH, selectable=totals, confirmed=totals, exports=[export]),
        "prefiling_form": dict(period=MONTH, tax_type="vat", output_tax="13.01", input_tax="13.00",
                               deductible_tax="13.00", transfer_out=None, opening_credit="0", closing_credit=None, payable=None),
        "postfiling_receipts": dict(period=MONTH, taxes={"vat": dict(declared="5.10", paid="0", refunded=None, receipt_id="R1")},
                                    social=[dict(insurance="合成险", unit=dict(due="1.25", rate="0.01"), personal=dict(due="0"))],
                                    financial_receipts=["F1"], income_certificates=["C1"]),
        "credit_quota": dict(period=MONTH, available="19.99", total="20"),
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr("invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics", lambda *a, **k: None)
    real_connect = socket.socket.connect

    def refuse_connect(self, address):
        # Windows asyncio/anyio socketpair() connects loopback sockets internally.
        if os.name == "nt" and isinstance(address, tuple) and address and address[0] in {"127.0.0.1", "::1"}:
            return real_connect(self, address)
        pytest.fail("unexpected network")

    monkeypatch.setattr(socket.socket, "connect", refuse_connect)
    app = create_app(tmp_path / "app")
    client = TestClient(app)
    root = tmp_path / "合成"
    root.mkdir()
    company = _company(client, root)
    base = f"/api/v1/companies/{company}/etax/"

    def post(path, **kw):
        return client.post(base + path, json={**SUBJECT, **kw})

    return app, root, client, base, post


def stage(post):
    assert post("subject/bind", revision=0, confirm=True).status_code == 200
    result = post("snapshots", revision=1, snapshots=examples())
    assert result.status_code == 200, result.text
    assert result.json()["snapshots"] == examples()


def confirmation_body(post):
    preview = post(PREVIEW)
    assert preview.status_code == 200, preview.text
    assert preview.json()["changes"]
    return {"confirm": True, **{k: preview.json()[k] for k in ("tax_revision", "declaration_revision", "preview_hash")}}


def test_guardrails_and_zero_echo(env, caplog):
    _, root, client, base, post = env
    payload = client.get("/api/v1/etax/guardrails").json()
    matrix = payload["matrix"]
    assert set(matrix) == {"red", "yellow", "green"}
    assert payload["blacklist"] == et.ACTIONS and payload["forbidden"] == et.FORBIDDEN
    assert not set(et.ACTIONS) & set(matrix["red"])
    sentinel = "PRIVATE-SYNTHETIC"
    markers = [*matrix["red"], *et.CREDENTIALS, "Password", "cookie", "set-cookie",
               "auth_code", "email_auth_code", "session_id"]
    for marker in markers:
        for nested in ({marker: sentinel}, {"reason": marker + sentinel}):
            response = post("snapshots", snapshots={"abnormal_invoices": [nested]})
            assert response.status_code == 422 and response.json()["error"]["code"] == "ETAX_FORBIDDEN"
            assert sentinel not in response.text and sentinel not in caplog.text
            assert response.headers["cache-control"] == "private, no-store"
    url = base + "subject/bind"
    assert client.post(url, content="{}").status_code == 415
    assert client.post(url, json={}, headers={"Origin": "https://testserver"}).status_code == 403
    headers = {"content-type": "application/json"}
    assert client.post(url, content='{"x":{"k":1,"k":2}}', headers=headers).status_code == 422
    assert client.post(url, content=b"x"*(et.LIMIT+1), headers=headers).status_code == 413
    assert not _tree(root)


def green_examples():
    data = json.loads(json.dumps(examples()))
    data["taxpayer_profile"].update(
        tax_types=["增值税"], qualifications=["增值税即征即退税"],
        filing_window="2026年6月申报期",
        todos=[dict(item="本期应申报增值税", period=MONTH, deadline=None),
               dict(item="待签收文书", period=MONTH, deadline=None)],
    )
    data["abnormal_invoices"][0]["reason"] = "走逃失联企业开具异常凭证"
    data["postfiling_receipts"]["financial_receipts"] = ["2026-06 财务报表申报回执"]
    data["postfiling_receipts"]["income_certificates"] = ["2026-06 企业所得税已申报凭证"]
    data["postfiling_receipts"]["taxes"]["vat"]["receipt_id"] = "缴款回执001"
    return data


def test_green_evidence_text_stages_and_reconciles(env):
    _, root, _, _, post = env
    assert post("subject/bind", revision=0, confirm=True).status_code == 200
    data = green_examples()
    result = post("snapshots", revision=1, snapshots=data)
    assert result.status_code == 200, result.text
    assert result.json()["snapshots"] == data
    reconciled = post(COMPARE, period=MONTH)
    assert reconciled.status_code == 200, reconciled.text
    assert reconciled.json()["flags"][0]["reason"] == "走逃失联企业开具异常凭证"
    assert reconciled.json()["fields"]["output_tax"]["status"] == "needs_review"


def test_short_actions_are_contextual_and_zero_echo(env, caplog):
    _, root, client, base, post = env
    sentinel = "PRIVATE-ACTION"
    controls = "action op operation command target zone menu button url path route endpoint".split()

    def rejected(payload):
        response = client.post(base + "snapshots", json={**SUBJECT, **payload})
        assert response.status_code == 422 and response.json()["error"]["code"] == "ETAX_FORBIDDEN"
        assert sentinel not in response.text and sentinel not in caplog.text

    for action in et.ACTIONS:
        caplog.clear()
        rejected({action: sentinel})
        rejected({"snapshots": {"action": f"请{action}并把{sentinel}带回"}})
        rejected({"snapshots": {"abnormal_invoices": [{"reason": action}]}})
        rejected({"snapshots": {"taxpayer_profile": {"todos": [{"item": f"  {action}！ "}]}}})
    for control in controls:
        caplog.clear()
        rejected({"snapshots": {control: "本期应申报增值税"}})
    for spoofed in (
        {"action": {"abnormal_invoices": {"reason": f"提交{sentinel}"}}},
        {"snapshots": {"command": {"taxpayer_profile": {"todos": [{"item": f"请提交{sentinel}"}]}}}},
        {"snapshots": {"postfiling_receipts": {"taxes": {"action": {"receipt_id": f"请提交{sentinel}"}}}}},
    ):
        caplog.clear()
        rejected(spoofed)
    assert not _tree(root)


def test_identity_before_any_write(env, monkeypatch):
    app, root, client, base, post = env
    assert post(PREVIEW).status_code == 409
    for value in ("A"*64, "0"*63, "plaintext"):
        assert post("subject/bind", subject_fingerprint=value, revision=0, confirm=True).status_code == 422
    assert post("subject/bind", revision=0, confirm=1).status_code == 422
    assert not _tree(root)
    stage(post)
    before = _tree(root)
    for path in ("snapshots", COMPARE, PREVIEW, CONFIRM):
        assert post(path, identity_switched=True).json()["error"]["code"] == "ETAX_IDENTITY_SWITCHED"
        mismatch = post(path, subject_fingerprint="d"*64)
        assert mismatch.status_code == 409 and mismatch.json()["error"]["code"] == "ETAX_SUBJECT_FINGERPRINT_MISMATCH"
    assert post("subject/bind", revision=1, confirm=True).status_code == 409
    assert post("snapshots", snapshots=examples(), revision=1).status_code == 409
    assert _tree(root) == before
    assert post("subject/bind", revision=2, confirm=True, subject_fingerprint="d"*64).json()["snapshots"] == {}
    monkeypatch.setattr(app.state.invoice_hub.company_views, "bound_source_roles", lambda _: {"cost_invoice_dir"})
    assert client.get(base+"state").status_code == post(PREVIEW).status_code == 409


def test_closed_schemas(env):
    _, root, _, _, post = env
    stage(post)
    before = _tree(root)
    for key in examples():
        assert post("snapshots", revision=2, snapshots={key: {"unknown": True}}).status_code == 422
    for field, val in (("available", 1.25), ("total", 2), ("available", "1e3"), ("period", "2026-13"), ("available", "21")):
        quota = examples()["credit_quota"]
        quota[field] = val
        assert post("snapshots", revision=2, snapshots={"credit_quota": quota}).status_code == 422
    bad = examples()
    bad["postfiling_receipts"]["social"][0]["unit"]["rate"] = 0.01
    assert post("snapshots", revision=2, snapshots=bad).status_code == 422
    assert _tree(root) == before


def test_real_projection_and_cache_only(env):
    app, root, _, _, post = env
    stage(post)
    cache = app.state.tax_kb.cache
    before = _tree(root)
    missing = post(COMPARE, period=MONTH).json()
    assert missing["fields"]["deductible_tax"]["book_value"] is None
    assert missing["fields"]["input_tax"]["status"] == "needs_review"
    assert missing["draft_status"] == "未生成" and missing["references"] == []
    assert _tree(root) == before and not cache.path.exists()
    for key, number in (("成本发票", NUMBER), ("开具发票", "2"*20)):
        folder = root / key
        folder.mkdir()
        (folder / "a.xml").write_text(_xml_invoice(number, "甲", "乙", [("12E", "1", "100.00", "13.00", "钢筋")]), encoding="utf8")
        _sync(app, folder)
    write_list(root / "进项抵扣" / "用途.xlsx", [row(NUMBER, 100, 13)])
    cache.upsert(doc("risk", title="合成异常凭证核对"), "curated_seed")
    before = _tree(root)
    data = post(COMPARE, period=MONTH).json()
    assert _tree(root) == before
    assert data["fields"]["input_tax"]["matched"] and data["fields"]["deductible_tax"]["matched"]
    assert data["fields"]["output_tax"]["diff"] == "0.01"
    assert data["flags"][0]["cost_match"] and data["flags"][0]["deduction_match"]
    assert data["deduction_blocked"] and data["risk_level"] == "red"
    assert data["blockers"][0]["code"] == "ABNORMAL_INVOICE_RED_FLAG"
    assert data["references"][0]["title"] == "合成异常凭证核对"
    assert post("snapshots", revision=2, snapshots={"abnormal_invoices": []}).status_code == 200
    assert post(COMPARE, period=MONTH).json()["deduction_blocked"]
    resolved = examples()["abnormal_invoices"][0] | {"resolved": True}
    assert post("snapshots", revision=3, snapshots={"abnormal_invoices": [resolved]}).status_code == 200
    assert not post(COMPARE, period=MONTH).json()["deduction_blocked"]


def test_writeback_preserves_manual_and_salary_and_rejects_replay(env):
    _, root, client, base, post = env
    stage(post)
    tax, decl = root / et.TAX, root / et.DRAFT / et.DECL
    tax.write_text(json.dumps({"version": 1, "revision": 4, "months": {MONTH: {"vat": {"assessment": _assumption()},
                   "stamp": {"paid": "2", "source": "手工"}}, "2026-05": {}}}), encoding="utf8")
    decl.write_text(json.dumps({"月度增值税": {MONTH: {"状态": "手工"}}, "保留": 3,
                                "社保明细": {"2026-05": {"单位部分": "2", "个人部分": "0"}}}), encoding="utf8")
    workbook(root / "工资社保" / "工资.xlsx")
    salary = base.removesuffix("etax/")+"salary"
    assert client.put(salary, json=confirmation(client.get(salary).json())).status_code == 200
    old = json.loads(decl.read_bytes())
    before = _tree(root)
    body = confirmation_body(post)
    assert confirmation_body(post) == body and _tree(root) == before
    for key, value in (("tax_revision", 3), ("declaration_revision", "0"*64), ("preview_hash", "1"*64)):
        assert post(CONFIRM, **(body | {key: value})).status_code == 409
    assert post(CONFIRM, **(body | {"confirm": False})).status_code == 422
    assert _tree(root) == before
    assert post(CONFIRM, **body).status_code == 200
    saved = et.company_tax.CompanyTaxService._state(root)
    assert saved["revision"] == 5 and "2026-05" in saved["months"]
    vat = saved["months"][MONTH]["vat"]
    assert vat["assessment"] == _assumption() and vat["paid"] == "0.00" and vat["declared"] == "5.10"
    assert saved["months"][MONTH]["stamp"]["paid"] == "2"
    data, _ = et.company_payroll._tax_state(root)
    for key in ("工资明细", "保留", "月度增值税"):
        assert data[key] == old[key]
    assert data["社保明细"]["2026-05"] == old["社保明细"]["2026-05"]
    assert data["社保明细"][MONTH]["单位部分"] == "1.25"
    before = _tree(root)
    assert post(CONFIRM, **body).status_code == 409 and _tree(root) == before


def test_actual_drift_and_second_write_failure(env, monkeypatch):
    _, root, _, _, post = env
    stage(post)
    tax, decl = root / et.TAX, root / et.DRAFT / et.DECL
    body = confirmation_body(post)
    assert not tax.exists() and not decl.exists()
    decl.write_bytes(b"{}")
    assert post(CONFIRM, **body).status_code == 409
    body = confirmation_body(post)
    original = b'{"version":1,"months":{},"revision":0}'
    tax.write_bytes(original)
    assert post(CONFIRM, **body).status_code == 409
    body = confirmation_body(post)
    write = et.write_state

    def fail(directory, name, *args, **kw):
        if name == et.DECL:
            raise OSError
        write(directory, name, *args, **kw)

    monkeypatch.setattr(et, "write_state", fail)
    assert post(CONFIRM, **body).status_code == 409
    assert tax.read_bytes() == original and decl.read_bytes() == b"{}"
    assert not list(root.rglob(".*"))


def test_os_link_unavailable_still_confirms_with_backup(env, monkeypatch):
    _, root, _, _, post = env
    stage(post)
    tax = root / et.TAX
    tax.write_bytes(b'{"version":1,"revision":0,"months":{}}')

    def no_link(*args, **kwargs):
        raise NotImplementedError("hard links unavailable")

    monkeypatch.setattr(et.os, "link", no_link)
    body = confirmation_body(post)
    assert post(CONFIRM, **body).status_code == 200
    saved = et.company_tax.CompanyTaxService._state(root)
    assert saved["revision"] == 1 and saved["months"][MONTH]["vat"]["declared"] == "5.10"
    assert set(saved["months"][MONTH]["vat"]) == {"declared", "paid", "assessment", "source"}
    assert saved["months"][MONTH]["vat"]["assessment"] is None
    assert not (root / ".电税原税费记录.bak").exists()
    assert not (root / et.DRAFT / et.JOURNAL).exists()
    assert not list(root.rglob(".*"))


def test_os_link_unavailable_rolls_back_second_write(env, monkeypatch):
    _, root, _, _, post = env
    stage(post)
    tax, decl = root / et.TAX, root / et.DRAFT / et.DECL
    original = b'{"version":1,"revision":0,"months":{}}'
    tax.write_bytes(original)
    decl.write_bytes(b"{}")
    body = confirmation_body(post)
    write = et.write_state

    def no_link(*args, **kwargs):
        raise NotImplementedError("hard links unavailable")

    def fail(directory, name, *args, **kw):
        if name == et.DECL:
            raise OSError
        write(directory, name, *args, **kw)

    monkeypatch.setattr(et.os, "link", no_link)
    monkeypatch.setattr(et, "write_state", fail)
    assert post(CONFIRM, **body).status_code == 409
    assert tax.read_bytes() == original and decl.read_bytes() == b"{}"
    assert not (root / ".电税原税费记录.bak").exists()
    assert not (root / et.DRAFT / et.JOURNAL).exists()
    assert not list(root.rglob(".*"))
    monkeypatch.setattr(et, "write_state", write)
    assert post(CONFIRM, **body).status_code == 200


@pytest.mark.parametrize("name", [et.TAX, et.DECL, et.STAGE])
def test_damage_size_and_links(env, name, tmp_path):
    _, root, _, _, post = env
    stage(post)
    path = (root if name == et.TAX else root / et.DRAFT) / name
    for raw in (b"{", b'{"a":1,"a":2}', b" "*(et.LIMIT+1)):
        path.write_bytes(raw)
        assert post(PREVIEW).status_code == 409 and path.read_bytes() == raw
        if name == et.STAGE:
            assert post("subject/bind", revision=0, confirm=True).status_code == 409
    path.unlink()
    target = tmp_path / "outside"
    target.write_bytes(b"{}")
    path.symlink_to(target)
    assert post(PREVIEW).status_code == 409
    assert path.is_symlink() and target.read_bytes() == b"{}"


def test_draft_directory_link(env, tmp_path):
    _, root, _, _, post = env
    target = tmp_path / "outside"
    target.mkdir()
    (root / et.DRAFT).symlink_to(target, target_is_directory=True)
    assert post("subject/bind", revision=0, confirm=True).status_code == 409
    assert not _tree(target)



def test_other_month_list_is_unknown_and_cost_match_is_independent(env):
    app, root, _, _, post = env
    stage(post)
    folder = root / "成本发票"
    folder.mkdir()
    (folder / "a.xml").write_text(_xml_invoice(NUMBER, "甲", "乙", [("12E", "1", "100", "13", "钢筋")]), encoding="utf8")
    _sync(app, folder)
    assert post(COMPARE, period=MONTH).json()["flags"][0]["cost_match"]
    write_list(root / "进项抵扣" / "上期.xlsx", [row(NUMBER, 100, 13)], period="202605")
    data = post(COMPARE, period=MONTH).json()
    assert data["fields"]["deductible_tax"]["status"] == "needs_review"
    assert data["fields"]["deductible_tax"]["book_value"] is None
    assert data["deduction_blocked"]


def test_empty_targets_confirm_and_receipt_recovery(env):
    _, root, client, base, post = env
    stage(post)
    body = confirmation_body(post)
    assert post(CONFIRM, **body).status_code == 200
    assert client.get(base + "state").json()["applied_previews"] == [body["preview_hash"]]
    assert et.company_tax.CompanyTaxService._state(root)["revision"] == 1
    assert et.company_payroll._tax_state(root)[0]["社保明细"][MONTH]["个人部分"] == "0.00"
    (root / et.DRAFT / et.JOURNAL).write_bytes(b"{}")
    assert post(CONFIRM, **body).json()["error"]["code"] == "ETAX_RECOVERY_REQUIRED"


def test_unknown_social_and_snapshot_drift(env):
    _, root, _, _, post = env
    stage(post)
    body = confirmation_body(post)
    assert post("snapshots", revision=2, snapshots={"credit_quota": examples()["credit_quota"]}).status_code == 200
    assert post(CONFIRM, **body).status_code == 409
    evidence = examples()["postfiling_receipts"]
    evidence["social"][0]["unit"]["due"] = None
    assert post("snapshots", revision=3, snapshots={"postfiling_receipts": evidence}).status_code == 200
    assert post(PREVIEW).json()["error"]["code"] == "ETAX_INCOMPLETE_SOCIAL"
    assert not (root / et.TAX).exists() and not (root / et.DRAFT / et.DECL).exists()


def test_sales_and_input_amount_compare_and_warnings(env):
    app, root, _, _, post = env
    stage(post)
    form = examples()["prefiling_form"] | {
        "output_tax": "26.03", "input_tax": "13.01", "deductible_tax": "13.01",
        "output_sales": "200.21", "input_amount": "100.10",
    }
    assert post("snapshots", revision=2, snapshots={"prefiling_form": form}).status_code == 200
    initial = post(COMPARE, period=MONTH).json()
    assert "source_missing_dir" in {warning["code"] for warning in initial["warnings"]}
    cost, sale = root / "成本发票", root / "开具发票"
    cost.mkdir()
    sale.mkdir()
    (cost / "a.xml").write_text(_xml_invoice(NUMBER, "乙公司", "甲公司", [("12E", "1", "100.10", "13.01", "钢筋")]), encoding="utf8")
    (sale / "b.xml").write_text(_xml_invoice("20000000000000000002", "甲公司", "丙公司", [("12E", "1", "200.20", "26.03", "钢材")]), encoding="utf8")
    unsynced = post(COMPARE, period=MONTH)
    assert unsynced.status_code == 200, unsynced.text
    assert "source_never_built" in {warning["code"] for warning in unsynced.json()["warnings"]}
    _sync(app, cost)
    _sync(app, sale)
    data = post(COMPARE, period=MONTH).json()
    assert data["fields"]["output_sales"]["book_value"] == "200.20"
    assert data["fields"]["output_sales"]["diff"] == "0.01"
    assert data["fields"]["output_sales"]["status"] == "different"
    assert data["fields"]["input_amount"]["book_value"] == "100.10"
    assert data["fields"]["input_amount"]["diff"] == "0.00"
    assert data["fields"]["input_amount"]["matched"] is True
    assert "source_stale" not in {warning["code"] for warning in data["warnings"]}
    (cost / "c.xml").write_text(_xml_invoice("10000000000000000003", "乙公司", "甲公司", [("12E", "1", "1.00", "0.13", "钢钉")]), encoding="utf8")
    stale = post(COMPARE, period=MONTH)
    assert stale.status_code == 200, stale.text
    assert "source_stale" in {warning["code"] for warning in stale.json()["warnings"]}
    undated = _xml_invoice("10000000000000000004", "乙公司", "甲公司", [("12E", "1", "1.00", "0.13", "钢钉")])
    (cost / "d.xml").write_text(undated.replace("<IssueDate>2026-06-30</IssueDate>", "<IssueDate></IssueDate>"), encoding="utf8")
    _sync(app, cost)
    dated = post(COMPARE, period=MONTH).json()
    assert "undated_invoices" in {warning["code"] for warning in dated["warnings"]}


@pytest.mark.parametrize("taxes", [{}, {"vat": {"receipt_id": "R1"}}])
def test_social_only_writeback_keeps_tax_untouched(env, taxes):
    _, root, _, _, post = env
    assert post("subject/bind", revision=0, confirm=True).status_code == 200
    data = green_examples()
    data["postfiling_receipts"]["taxes"] = taxes
    assert post("snapshots", revision=1, snapshots=data).status_code == 200
    tax = root / et.TAX
    preview = post(PREVIEW)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["tax_revision"] == 0
    assert all(change["path"][0] == et.DECL for change in body["changes"])
    confirmation = {"confirm": True, **{key: body[key] for key in ("tax_revision", "declaration_revision", "preview_hash")}}
    result = post(CONFIRM, **confirmation)
    assert result.status_code == 200, result.text
    assert result.json()["tax_revision"] == 0 and not tax.exists()
    assert et.company_tax.CompanyTaxService._state(root)["revision"] == 0
    saved, _ = et.company_payroll._tax_state(root)
    assert saved["社保明细"][MONTH]["单位部分"] == "1.25"
    assert saved["电税回写回执"][body["receipt"]] == body["preview_hash"]
    after = _tree(root)
    assert post(CONFIRM, **confirmation).status_code == 409
    assert _tree(root) == after and not tax.exists()
    assert not list(root.rglob(".*"))
