"""Independent declaration initialization and its hand-off to the voucher pipeline."""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from invoice_hub.bank.vouchers import build_tax_template
from test_company_payroll import _confirmation
from test_company_salary import ROWS, confirmation, workbook
from test_company_views import _company, _tree
from test_company_views import app as app
from test_company_views import client as client
from test_source_bindings import _bind
from test_source_bindings import bound_env as bound_env
from test_voucher_pipeline import AUG, JUL, build, generate


@pytest.fixture
def empty(client, tmp_path):
    root = tmp_path / "合成空公司"
    root.mkdir()
    cid = _company(client, root)
    return root, root / "做账草稿" / "申报数据.json", f"/api/v1/companies/{cid}/payroll-template"


def _request(client, url):
    response = client.get(url + "/preview")
    assert response.status_code == 200, response.text
    return {"preview_hash": response.json()["preview_hash"], "confirm": True}


def _error(response, code, status=409):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code


def test_only_declaration_created_and_existing_bytes_preserved(client, empty):
    root, path, url = empty
    body = _request(client, url)
    assert client.get(url + "/preview").json() == {
        "ok": True, "company_id": url.split("/")[-2], "relative_path": "做账草稿/申报数据.json",
        "tax_revision": None, "tax_file": False, "salary_months": [], "social_months": [],
        "action": "create", "preview_hash": body["preview_hash"],
    }
    assert not _tree(root)
    result = client.post(url + "/initialize", json=body).json()
    assert set(_tree(root)) == {"做账草稿", "做账草稿/申报数据.json"}
    assert json.loads(path.read_bytes()) == build_tax_template([])
    assert result == {"ok": True, "created": True, "tax_file": True, "voucher_created": False,
                      "tax_revision": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "salary_months": [], "social_months": []}
    _error(client.post(url + "/initialize", json=body), "PAYROLL_TEMPLATE_STALE")
    raw = b'{ "custom":  1 }\n'
    path.write_bytes(raw)
    before = _tree(root)
    assert client.get(url + "/preview").json()["action"] == "exists"
    assert client.post(url + "/initialize", json=_request(client, url)).json() == {
        **result, "created": False, "tax_revision": hashlib.sha256(raw).hexdigest()}
    assert path.read_bytes() == raw and _tree(root) == before


@pytest.mark.parametrize("change", ["file", "edit", "root", "draft", "delete"])
def test_preview_invalidated_before_confirmation(client, empty, change):
    root, path, url = empty
    if change != "root":
        path.parent.mkdir()
    if change in {"edit", "delete"}:
        path.write_bytes(b"{}")
    body = _request(client, url)
    if change == "delete":
        path.unlink()
    elif change in {"file", "edit"}:
        path.write_bytes(b'{ "external": true }')
    else:
        folder = root if change == "root" else path.parent
        folder.rename(folder.with_name("原目录"))
        folder.mkdir()
    before = _tree(root)
    _error(client.post(url + "/initialize", json=body), "PAYROLL_TEMPLATE_STALE")
    assert before == _tree(root)


@pytest.mark.parametrize(
    "raw",
    [
        b"[",
        b"[]",
        b'{"a":1,"a":2}',
        b" " * (2 * 1024 * 1024) + b"{}",
        b'{"a":NaN}',
        '{"月度增值税":{"2026-08":[]}}'.encode(),
        '{"工资明细":[]}'.encode(),
        '{"社保明细":{"2026-14":{}}}'.encode(),
    ],
    ids=[
        "truncated_json",
        "json_array",
        "duplicate_key",
        "oversized_2mib",
        "nan_literal",
        "invalid_vat_entry",
        "invalid_salary_type",
        "invalid_social_month",
    ],
)
def test_bad_declaration_never_overwritten(client, empty, raw):
    _, path, url = empty
    path.parent.mkdir()
    body = _request(client, url)
    path.write_bytes(raw)
    _error(client.get(url + "/preview"), "PAYROLL_TAX_UNREADABLE")
    _error(client.post(url + "/initialize", json=body), "PAYROLL_TAX_UNREADABLE")
    assert path.read_bytes() == raw


def test_template_preserves_existing_month_and_quarter_entries(client, empty):
    _, path, url = empty
    path.parent.mkdir()
    template = build_tax_template([JUL, AUG])
    assert set(template["月度增值税"]) == {JUL, AUG} and set(template["季度税费"]) == {"2026-Q3"}
    template["月度增值税"][JUL]["状态"] = "已申报"
    raw = json.dumps(template, indent=4).encode()
    path.write_bytes(raw)
    result = client.post(url + "/initialize", json=_request(client, url)).json()
    assert not result["created"] and result["salary_months"] == result["social_months"] == []
    assert path.read_bytes() == raw


def test_request_validation_and_origin(client, empty):
    root, _, url = empty
    body = _request(client, url)
    for bad in ([], {}, {"confirm": True}, {"preview_hash": body["preview_hash"]}, {**body, "extra": 1},
                *({**body, "confirm": value} for value in (1, False, "true", None)),
                *({**body, "preview_hash": value} for value in (None, 1, [], "", "bad"))):
        _error(client.post(url + "/initialize", json=bad), "PAYROLL_TEMPLATE_INVALID", 422)
    duplicate = json.dumps(body).replace('"confirm": true', '"confirm": false,"confirm": true')
    _error(client.post(url + "/initialize", content=duplicate), "PAYROLL_TEMPLATE_INVALID", 422)
    assert client.post(url + "/initialize", json=body, headers={"Origin": "https://foreign.invalid"}).status_code == 403
    assert client.get("/api/v1/companies/missing/payroll-template/preview").status_code == 404
    assert not _tree(root)


@pytest.mark.parametrize("link", ["file", "draft", "root"])
def test_link_never_followed(tmp_path, client, empty, link):
    root, path, url = empty
    body = _request(client, url)
    other = tmp_path / "隔离"
    other.mkdir()
    if link == "root":
        root.rename(tmp_path / "原公司")
        root.symlink_to(other, target_is_directory=True)
    elif link == "draft":
        path.parent.symlink_to(other, target_is_directory=True)
    else:
        path.parent.mkdir()
        target = other / "原件"
        target.write_bytes(b"{}")
        path.symlink_to(target)
    before = _tree(other)
    assert client.get(url + "/preview").status_code == 409
    assert client.post(url + "/initialize", json=body).status_code == 409
    assert _tree(other) == before


@pytest.mark.parametrize("replace_directory", [False, True])
def test_external_race_at_publication(client, empty, monkeypatch, replace_directory):
    root, path, url = empty
    body = _request(client, url)
    link = os.link

    def race(*args, **kwargs):
        if replace_directory:
            path.parent.rename(root / "已移走")
            path.parent.mkdir()
        path.write_bytes(b'{"external":true}')
        link(*args, **kwargs)

    monkeypatch.setattr(os, "link", race)
    _error(client.post(url + "/initialize", json=body), "PAYROLL_TEMPLATE_CREATE_CONFLICT")
    assert path.read_bytes() == b'{"external":true}'
    assert not list(path.parent.glob("*.tmp"))
    # Without POSIX dir_fd (Windows), write_state deliberately refuses to unlink
    # inside a swapped-out directory once its identity no longer matches.
    if not replace_directory or os.open in os.supports_dir_fd:
        assert not list(root.rglob("*.tmp"))


def test_concurrent_initializations_publish_once(client, empty):
    _, _, url = empty
    body = _request(client, url)

    def initialize():
        return client.post(url + "/initialize", json=body)

    with ThreadPoolExecutor(2) as pool:
        responses = [f.result(timeout=10) for f in [pool.submit(initialize) for _ in range(2)]]
    success, conflict = sorted(responses, key=lambda r: r.status_code)
    assert success.json()["created"] is True
    _error(conflict, "PAYROLL_TEMPLATE_STALE")


def test_bound_company_cannot_preview_or_create(bound_env):
    _, api, service, root, _, cid, sid, _, scopes = bound_env
    url = f"/api/v1/companies/{cid}/payroll-template"
    body = _request(api, url)
    _bind(api, service, sid, cid, "cost_invoice_dir", scope=scopes[sid]["成本发票"])
    _error(api.get(url + "/preview"), "read_only_remote_unsupported")
    _error(api.post(url + "/initialize", json=body), "read_only_remote_unsupported")
    assert not (root / "做账草稿").exists()


def test_confirm_then_first_and_cross_month_drafts(app, client, tmp_path):
    root, drafts = build(app, client, tmp_path)
    base = drafts.removesuffix("/voucher-drafts")
    url = base + "/payroll-template"
    result = client.post(url + "/initialize", json=_request(client, url)).json()
    assert result["created"] and not result["voucher_created"]
    path = root / "做账草稿" / "申报数据.json"
    workbook(root / "工资社保" / "合成.xlsx", [[month, *row[1:]] for month in (AUG, JUL) for row in ROWS])
    for index in (1, 0):
        salary = client.get(base + "/salary").json()
        body = confirmation(salary, index)
        saved = client.put(base + "/salary", json=body)
        assert saved.status_code == 200, saved.text
        social = _confirmation(saved.json()["tax_revision"], body["month"])
        response = client.put(base + "/payroll", json=social)
        assert response.status_code == 200, response.text
    preview = client.get(url + "/preview").json()
    assert preview["salary_months"] == preview["social_months"] == [JUL, AUG]
    before = path.read_bytes()
    unchanged = client.post(url + "/initialize", json=_request(client, url)).json()
    assert not unchanged["created"] and unchanged["tax_revision"] == preview["tax_revision"]
    assert unchanged["salary_months"] == unchanged["social_months"] == [JUL, AUG]
    for end in (JUL, AUG, AUG):
        _, draft = generate(client, drafts, to=end)
        months = [JUL] if end == JUL else [JUL, AUG]
        for source, total in (("工资计提", "10000.00"), ("月末计提", "800.00")):
            assert sorted((v["month"], v["debit_total"]) for v in draft["vouchers"]
                          if v["source"] == source and (source == "工资计提" or "社保" in v["lines"][0]["summary"])) == [
                              (month, total) for month in months]
        assert path.read_bytes() == before
