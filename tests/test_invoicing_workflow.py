"""Synthetic end-to-end tests for local drafts and COST-08 receipt recovery."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal

import pytest

from invoice_hub.services.cost_reconciliation import STOCK_INVOICING_FILE
from invoice_hub.services.invoicing_plans import PROFILE_FILE
from invoice_hub.services.invoicing_staging import DRAFT_FILE
from test_cost_reconciliation import _read_stock, _save_estimates, _sync, _write_invoice
from test_cost_reconciliation import env as env

BUYER = "91320000000000001X"
MAPPING = {"tax_code": "1060201070000000000", "official_short_cat": "金属材料", "tax_rate": "0.13"}
OTHER = {**MAPPING, "tax_code": "1060201070000000001", "official_short_cat": "合成新简称"}


@pytest.fixture
def flow(env):
    _, client, root, cid, base = env
    view = _read_stock(client, base)
    key = next(r["key"] for r in view["items"] if r["spec"] == "14E")
    url = f"/api/v1/companies/{cid}/invoicing"

    def send(path, data=None, status=200, method=None, **kwargs):
        response = client.request(method or ("GET" if data is None else "POST"), url + "/" + path, json=data, **kwargs)
        assert response.status_code == status, response.text
        if status == 200:
            assert "no-store" in response.headers["cache-control"]
        return response.json()

    source = {k: view[k] for k in ("source_revision", "pricing_date")}
    profile = {**source, "profile_revision": 0, "buyers": {BUYER: "合成购方"}, "items": {key: MAPPING}}
    request = {**source, "revision": view["revision"], "invoice_type": "special", "price_mode": "tax_exclusive",
               "buyer_tax_id": BUYER, "credit_basis": "total_with_tax", "available_credit": "8000",
               "lines": [{"key": key, "quantity": "2.50", "unit_price": "200"}]}
    return send, profile, request, root


def approve(send, profile):
    preview = send("profile/preview", profile)
    body = {**profile, "preview_hash": preview["preview_hash"], "confirm": True}
    return send("profile", body, method="PUT")


def actual_for(plan):
    return {**{k: plan[k] for k in ("buyer_tax_id", "buyer_name", "invoice_type", "price_mode")},
            "total_with_tax": plan["totals"]["total_with_tax"],
            "lines": [{**{k: line[k] for k in ("tax_code", "unit_price", "quantity", "tax_rate", "tax_amount",
                                                "amount", "spec", "unit")},
                       "name": f"*{line['official_short_cat']}*{line['item_name']}"} for line in plan["lines"]]}


def prepare(flow, *, setup=True):
    send, profile, request, _ = flow
    if setup:
        approve(send, profile)
    preview = send("draft/plan/preview", request)
    key = preview["plan_hash"]
    body = {"plan_hash": key, "request": request, "confirm": True, "draft_revision": 0}
    assert send("draft/plan", body)["status"] == "planned"
    assert not send("draft/plan", body)["changed"]
    return key, actual_for(preview["plan"])


def stage(flow, number="12345678901234567890", *, setup=True):
    send = flow[0]
    key, actual = prepare(flow, setup=setup)
    verify = {"plan_hash": key, "draft_revision": 1, "actual": actual}
    assert send("draft/verify", verify)["status"] == "verified"
    assert not send("draft/verify", verify)["changed"]
    issued = {"invoice_number": number, "invoice_date": "2026-07-31", "actual": actual}
    body = {"plan_hash": key, "draft_revision": 2, "issued": issued}
    result = send("draft/stage", body)
    assert result["status"] == "staged"
    assert result["stage"]["gross_unit_prices"] == ["226"]
    assert not send("draft/stage", body)["changed"]
    return {"plan_hash": key, "draft_revision": 3, "stage_hash": result["stage_hash"], "confirm": True}


def test_receipt_and_estimate_are_atomic_and_sales_take_over(flow, env):
    app, client, root, _, base = env
    send, _, request, _ = flow
    confirm = stage(flow)
    assert not (root / STOCK_INVOICING_FILE).exists()
    send("draft/confirm", {**confirm, "confirm": False}, 422)
    send("draft/confirm", {**confirm, "stage_hash": "0" * 64}, 409)
    assert not (root / STOCK_INVOICING_FILE).exists()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: send("draft/confirm", confirm), range(2)))
    assert sorted(r["changed"] for r in results) == [False, True]
    key = request["lines"][0]["key"]
    result = send("draft/plans/" + confirm["plan_hash"])
    assert result["status"] == "confirmed" and result["receipt"]["quantities"] == {key: "2.5"}
    view = _read_stock(client, base)
    assert view["revision"] == 1
    row = next(r for r in view["items"] if r["key"] == key)
    assert row["state"] == "estimate_only" and row["remaining_quantity"] == "7.5"
    _write_invoice(root, "开具发票", "12345678901234567890", "2026-07-31", "2.5", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    view = _read_stock(client, base)
    row = next(r for r in view["items"] if r["key"] == key)
    assert row["state"] == "auto_reconciled" and row["remaining_quantity"] == "7.5"
    assert send("draft/plans?with_sales=true")["plans"][0]["candidate_numbers"] == ["12345678901234567890"]
    candidates = send("draft/plans/" + confirm["plan_hash"] + "/candidates")
    assert candidates["items"][0]["number"] == "12345678901234567890"
    assert "购方" in candidates["items"][0]["differences"]
    assert not send("draft/confirm", confirm)["changed"]
    _save_estimates(client, base, view, {key: "3"})
    assert send("draft/plans/" + confirm["plan_hash"])["receipt"] == result["receipt"]


def test_partial_issuance_reopens_only_after_each_matching_sale(flow, env):
    app, client, root, _, base = env
    send, _, req, _ = flow
    line = req["lines"][0]
    key = line["key"]

    def refresh():
        view = _read_stock(client, base)
        req.update(revision=view["revision"], source_revision=view["source_revision"])
        return next(row for row in view["items"] if row["key"] == key)

    first = stage(flow)
    receipt1 = send("draft/confirm", first)["receipt"]
    assert refresh()["draft_confirmed"]
    line["quantity"] = "3.0"
    assert "未核销" in send("draft/plan/preview", req, 422)["detail"]
    _write_invoice(root, "开具发票", receipt1["invoice_number"], "2026-07-31", "2.5", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    row = refresh()
    assert row["state"] == "auto_reconciled" and not row.get("draft_confirmed")
    assert row["remaining_quantity"] == "7.5"
    line["quantity"] = "7.50000001"
    send("draft/plan/preview", req, 422)
    line["quantity"] = "3.0"
    second = stage(flow, "2" * 20, setup=False)
    receipt2 = send("draft/confirm", second)["receipt"]
    assert receipt1["quantities"] == {key: "2.5"} and receipt2["quantities"] == {key: "3"}
    row = refresh()
    assert _read_stock(client, base)["estimates"] == {key: "5.5"}
    assert row["actual_issued_quantity"] == "2.5" and row["effective_issued_quantity"] == "5.5"
    assert row["draft_confirmed"] and row["remaining_quantity"] == "4.5"
    assert row["state"] == "mismatch" and row["highlight_danger"]
    send("draft/plan/preview", req, 422)
    _write_invoice(root, "开具发票", receipt2["invoice_number"], "2026-07-31", "3", "600", "78", spec="14E")
    _sync(app, root / "开具发票")
    row = refresh()
    assert row["state"] == "auto_reconciled" and not row.get("draft_confirmed")
    assert row["actual_issued_quantity"] == "5.5" and row["remaining_quantity"] == "4.5"
    before = (root / STOCK_INVOICING_FILE).read_bytes()
    for command, receipt in ((first, receipt1), (second, receipt2)):
        assert send("draft/plans/" + command["plan_hash"])["receipt"] == receipt
        assert not send("draft/confirm", command)["changed"]
    assert (root / STOCK_INVOICING_FILE).read_bytes() == before
    line["quantity"] = "4.5"
    send("draft/plan/preview", req)


@pytest.mark.parametrize("partial", ["0", "1"])
def test_equal_sales_total_does_not_replace_missing_or_wrong_receipt_line(flow, env, partial):
    app, client, root, _, base = env
    send, _, req, _ = flow
    receipt = send("draft/confirm", stage(flow))["receipt"]
    if partial == "1":
        _write_invoice(root, "开具发票", receipt["invoice_number"], "2026-07-31", "1", "200", "26", spec="14E")
    _write_invoice(root, "开具发票", "7", "2026-07-31", "2.5" if partial == "0" else "1.5",
                   "300", "39", spec="14E")
    _sync(app, root / "开具发票")
    view = _read_stock(client, base)
    row = next(r for r in view["items"] if r["spec"] == "14E")
    assert row["state"] == "auto_reconciled" and row["draft_confirmed"]
    req.update(revision=view["revision"], source_revision=view["source_revision"])
    send("draft/plan/preview", req, 422)


def test_list_plans_is_read_only_and_filters_resolved_status(flow, env):
    send, _, req, root = flow
    url = "draft/plans"
    assert send(url) == {"ok": True, "company_id": env[3], "plans": []}
    assert not any((root / f).exists() for f in (DRAFT_FILE, STOCK_INVOICING_FILE, PROFILE_FILE))
    for query in ("status=bad", "status=", "status=verified&status=planned"):
        send(url + "?" + query, status=422)
    send(url, status=403, headers={"Origin": "https://foreign.invalid"})
    first = stage(flow)
    req["available_credit"] = "7000"
    second = stage(flow, "2" * 20, setup=False)
    req["available_credit"] = "6000"
    verified, actual = prepare(flow, setup=False)
    send("draft/verify", {"draft_revision": 1, "plan_hash": verified, "actual": actual})
    req["available_credit"] = "5000"
    planned, _ = prepare(flow, setup=False)
    send("draft/confirm", first)
    expected = [planned, verified, second["plan_hash"], first["plan_hash"]]

    def files():
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}

    before = files()
    response = env[1].get(f"/api/v1/companies/{env[3]}/invoicing/draft/plans")
    assert response.headers["cache-control"] == "private, no-store"
    plans = response.json()["plans"]
    assert [p["plan_hash"] for p in plans] == sorted(expected, reverse=True)
    for revision, status in enumerate(("planned", "verified", "staged", "confirmed"), 1):
        summary, = send(url + "?status=" + status)["plans"]
        digest = expected[revision - 1]
        detail = send(url + "/" + digest)
        assert summary in plans
        assert summary == {
            "plan_hash": digest, "status": status, "draft_revision": revision,
            "pricing_date": req["pricing_date"], "buyer_tax_id": BUYER, "buyer_name": "合成购方",
            "invoice_type": "special", "price_mode": "tax_exclusive", "line_count": 1,
            "totals": detail["plan"]["totals"], "stage_hash": detail["stage_hash"],
            "invoice_number": (detail["stage"] or {}).get("invoice_number"), "confirmed": revision == 4,
        }
    assert files() == before


def test_missing_data_needs_review_and_does_not_create_profile(flow):
    send, _, req, root = flow
    send("draft/plan/preview", req, 422)
    req.update(buyer_name="合成临时购方")
    req["lines"][0].update(MAPPING)
    preview = send("draft/plan/preview", req)
    assert len(preview["plan"]["supplements"]) == 2
    assert not (root / DRAFT_FILE).exists()
    body = {"plan_hash": preview["plan_hash"], "draft_revision": 0, "request": req, "confirm": True}
    send("draft/plan", body, 422)
    send("draft/plan", {**body, "confirm_supplements": True})
    assert not (root / PROFILE_FILE).exists() and send("profile")["buyers"] == {}


def test_explicit_per_invoice_override_and_permanent_code_edit(flow):
    send, profile, req, _ = flow
    key, actual = prepare(flow)
    line = req["lines"][0]
    line.update(OTHER)
    send("draft/plan/preview", req, 422)
    line["override_tax_code"] = True
    preview = send("draft/plan/preview", req)
    assert preview["plan"]["supplements"][0]["previous"] == MAPPING
    body = {"plan_hash": preview["plan_hash"], "draft_revision": 0, "request": req, "confirm": True}
    send("draft/plan", body, 422)
    send("draft/plan", {**body, "confirm_supplements": True})
    assert send("profile")["items"][line["key"]] == MAPPING
    patch = {**profile, "profile_revision": 1, "buyers": {}, "items": {line["key"]: {"tax_code": OTHER["tax_code"]}}}
    send("profile/preview", patch, 422)
    patch["items"][line["key"]] = OTHER
    preview = send("profile/preview", patch)
    assert preview["previous"]["items"][line["key"]] == MAPPING
    assert preview["profile"]["items"][line["key"]] == OTHER
    save = {**patch, "confirm": True, "preview_hash": preview["preview_hash"]}
    send("profile", {**save, "preview_hash": "0" * 64}, 409, "PUT")
    assert send("profile", save, method="PUT")["revision"] == 2
    send("profile", save, 409, "PUT")
    send("draft/verify", {"plan_hash": key, "draft_revision": 1, "actual": actual}, 409)
    for k in (*OTHER, "override_tax_code"):
        del line[k]
    assert send("draft/plan/preview", req)["plan"]["lines"][0]["tax_code"] == OTHER["tax_code"]


def test_wrong_identity_amount_or_forged_expectations_do_not_advance(flow):
    send = flow[0]
    key, actual = prepare(flow)
    body = {"plan_hash": key, "draft_revision": 1, "actual": actual}
    send("draft/verify", {**body, "expected": actual}, 422)
    for patch in ({"name": actual["lines"][0]["name"] + "附加"}, {"amount": "500.02"}, {"unit_price": 200.0},
                  {"tax_code": OTHER["tax_code"]}, {"tax_rate": "0.06"}, {"tax_amount": "64.99"}):
        wrong = deepcopy(body)
        wrong["actual"]["lines"][0].update(patch)
        send("draft/verify", wrong, 422)
    send("draft/verify", {**body, "actual": {**actual, "buyer_name": "另一个购方"}}, 422)
    assert send("draft/plans/" + key)["status"] == "planned"


def test_partial_profile_fills_only_missing_fields_and_blocks_overrides(flow):
    send, profile, req, root = flow
    line = req["lines"][0]
    profile["items"][line["key"]] = {"tax_code": MAPPING["tax_code"]}
    approve(send, profile)
    before = (root / PROFILE_FILE).read_bytes()
    send("draft/plan/preview", req, 422)
    line.update(official_short_cat=MAPPING["official_short_cat"], tax_rate="0.13")
    send("draft/plan/preview", {**req, "buyer_name": "不符"}, 422)
    send("draft/plan/preview", {**req, "available_credit": "1"}, 422)
    send("draft/plan/preview", {**req, "lines": [{**line, "amount": "1"}]}, 422)
    preview = send("draft/plan/preview", req)
    assert preview["plan"]["supplements"] == [
        {"key": line["key"], "official_short_cat": MAPPING["official_short_cat"], "tax_rate": "0.13"}]
    data = {"plan_hash": preview["plan_hash"], "draft_revision": 0, "confirm": True,
            "confirm_supplements": True, "request": req}
    changed = deepcopy(data)
    changed["request"]["lines"][0]["unit_price"] = "201"
    send("draft/plan", changed, 409)
    send("draft/plan", data)
    assert (root / PROFILE_FILE).read_bytes() == before


@pytest.mark.parametrize("change", ["stock", "source", "profile"])
def test_confirm_rechecks_every_revision(flow, env, change):
    app, client, root, _, base = env
    send, profile, req, _ = flow
    command = stage(flow)
    if change == "stock":
        _save_estimates(client, base, _read_stock(client, base), {req["lines"][0]["key"]: "1"})
    elif change == "source":
        _write_invoice(root, "成本发票", "88", "2026-07-10", "3", "30", "3.9", spec="14E")
        _sync(app, root / "成本发票")
    else:
        approve(send, {**profile, "profile_revision": 1, "items": {req["lines"][0]["key"]: OTHER}})
    before = _read_stock(client, base)
    send("draft/confirm", command, 409)
    assert _read_stock(client, base)["estimates"] == before["estimates"]
    assert send("draft/plans/" + command["plan_hash"])["status"] == "staged"


def test_invalid_stage_and_duplicate_number_do_not_touch_costs(flow):
    send, _, req, root = flow
    key, actual = prepare(flow)
    issued = {"invoice_number": "8" * 20, "invoice_date": "2026-07-31", "actual": actual}
    body = {"plan_hash": key, "draft_revision": 2, "issued": issued}
    send("draft/stage", body, 409)
    send("draft/verify", {"draft_revision": 1, "plan_hash": key, "actual": actual})
    wrong = deepcopy(body)
    wrong["issued"]["actual"]["lines"][0]["quantity"] = "2.49"
    send("draft/stage", wrong, 422)
    send("draft/stage", {**body, "issued": {**issued, "invoice_number": "3".zfill(20)}}, 409)
    send("draft/stage", body)
    req["available_credit"] = "7000"
    key2 = send("draft/plan/preview", req)["plan_hash"]
    send("draft/plan", {"request": req, "plan_hash": key2, "draft_revision": 0, "confirm": True})
    send("draft/verify", {"draft_revision": 1, "plan_hash": key2, "actual": actual})
    send("draft/stage", {**body, "plan_hash": key2}, 409)
    assert not (root / STOCK_INVOICING_FILE).exists()


def test_lost_confirmation_response_survives_restart(flow, env, monkeypatch):
    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app
    from invoice_hub.services import cost_reconciliation

    send, _, _, root = flow
    command = stage(flow)
    original = cost_reconciliation.write_state

    def write_then_fail(*args, **kwargs):
        original(*args, **kwargs)
        raise OSError("模拟回执丢失")

    monkeypatch.setattr(cost_reconciliation, "write_state", write_then_fail)
    send("draft/confirm", command, 409)
    file = root / STOCK_INVOICING_FILE
    before = file.read_bytes()
    restarted = TestClient(create_app(root.parent))
    base = f"/api/v1/companies/{env[3]}/invoicing/draft"
    assert restarted.get(base + "/plans/" + command["plan_hash"]).json()["status"] == "confirmed"
    assert restarted.get(base + "/plans?status=confirmed").json()["plans"][0]["plan_hash"] == command["plan_hash"]
    assert restarted.post(base + "/confirm", json=command).json()["changed"] is False
    assert file.read_bytes() == before


def test_unsafe_paths_and_damaged_files_fail_closed(flow):
    send, _, _, root = flow
    command = stage(flow)
    outside = root.parent / "unrelated.json"
    outside.write_text("unrelated", encoding="utf-8")
    link = root / STOCK_INVOICING_FILE
    link.symlink_to(outside)
    send("draft/confirm", command, 409)
    assert link.is_symlink() and outside.read_text(encoding="utf-8") == "unrelated"
    link.unlink()
    path = root / DRAFT_FILE
    corrupt = path.read_text(encoding="utf-8").replace("合成购方", "改动")
    path.write_text(corrupt, encoding="utf-8")
    send("draft/confirm", command, 422)
    assert path.read_text(encoding="utf-8") == corrupt and not link.exists()
    send("draft/plans/invalid", status=422)
    send("profile", status=403, headers={"Origin": "https://foreign.invalid"})
    send("draft/confirm", command, 403, headers={"Origin": "https://foreign.invalid"})


def test_existing_manual_estimate_is_not_double_counted(flow, env):
    send, profile, req, _ = flow
    _, client, _, _, base = env
    key = req["lines"][0]["key"]
    view = _save_estimates(client, base, _read_stock(client, base), {key: "2.50"})
    req["revision"] = view["revision"]
    approve(send, profile)
    before = (flow[3] / STOCK_INVOICING_FILE).read_bytes()
    send("draft/plan/preview", {**req, "lines": [{**req["lines"][0], "quantity": "3"}]}, 409)
    assert (flow[3] / STOCK_INVOICING_FILE).read_bytes() == before
    command = stage(flow, setup=False)
    send("draft/confirm", command)
    current = _read_stock(client, base)
    assert current["estimates"] == {key: "2.5"}
    assert current["revision"] == view["revision"] + 1
    send("draft/plan/preview", {**req, "revision": current["revision"]}, 422)


def test_two_items_keep_order_and_user_changes_are_explicit(flow, env):
    app, client, root, _, base = env
    send, _, req, _ = flow
    _write_invoice(root, "成本发票", "11", "2026-07-12", "5", "1000", "130", spec="16E")
    _sync(app, root / "成本发票")
    view = _read_stock(client, base)
    key = next(r["key"] for r in view["items"] if r["spec"] == "16E")
    req.update(source_revision=view["source_revision"], buyer_name="合成新购方", price_mode="tax_inclusive")
    req["lines"][0].update(MAPPING)
    req["lines"].append({"key": key, "quantity": "1", "unit_price": "113", **MAPPING})
    preview = send("draft/plan/preview", req)
    assert preview["plan"]["totals"]["total_with_tax"] == "613.00"
    key = preview["plan_hash"]
    send("draft/plan", {"request": req, "draft_revision": 0, "confirm": True,
                       "confirm_supplements": True, "plan_hash": key})
    actual = actual_for(preview["plan"])
    send("draft/verify", {"plan_hash": key, "draft_revision": 1,
                          "actual": {**actual, "lines": actual["lines"][::-1]}}, 422)
    shifted = deepcopy(actual)
    for row, delta in zip(shifted["lines"], ("0.01", "-0.01"), strict=True):
        row["tax_amount"] = str(Decimal(row["tax_amount"]) + Decimal(delta))
    send("draft/verify", {"plan_hash": key, "draft_revision": 1, "actual": shifted}, 422)
    send("draft/verify", {"plan_hash": key, "draft_revision": 1, "actual": actual})
    issued = {"invoice_number": "2" * 20, "invoice_date": "2026-07-31", "actual": actual}
    send("draft/stage", {"plan_hash": key, "draft_revision": 2, "issued": {**issued, "actual": shifted}}, 422)
    result = send("draft/stage", {"plan_hash": key, "draft_revision": 2, "issued": issued})
    assert result["stage"]["gross_unit_prices"] == ["200", "113"]


def test_plan_is_company_scoped_and_profile_save_requires_explicit_review(flow, env):
    from test_company_views import _company

    send, profile, _, root = flow
    preview = send("profile/preview", profile)
    send("profile", {**profile, "preview_hash": preview["preview_hash"], "confirm": False}, 422, "PUT")
    assert not (root / PROFILE_FILE).exists()
    key, _ = prepare(flow)
    other = root.parent / "合成公司乙"
    other.mkdir()
    cid = _company(env[1], other, revision=1, name="合成公司乙")
    url = f"/api/v1/companies/{cid}/invoicing"
    assert env[1].get(url + "/draft/plans").json()["plans"] == []
    assert env[1].get(url + "/draft/plans/" + key).status_code == 404
    assert env[1].get(url + "/profile").json()["items"] == {}
    (other / DRAFT_FILE).write_bytes((root / DRAFT_FILE).read_bytes())
    assert env[1].get(url + "/draft/plans/" + key).status_code == 422
    assert env[1].get(url + "/draft/plans").status_code == 422


def test_confirmed_draft_archives_to_bounded_volume_and_stays_readable(flow, env):
    from invoice_hub.services.company_files import state_size, write_state
    from invoice_hub.services.invoicing_staging import (
        VOLUME_DIR,
        _read_archived_records,
        _read_records,
        _trim_draft_state_for_limit,
    )

    _app, _client, root, cid, _base = env
    send = flow[0]
    confirm = stage(flow, number="12345678901234567890")
    result = send("draft/confirm", confirm)
    receipt = result["receipt"]
    state = _read_records(root, cid)

    assert state["revision"] == 3 and len(state["records"]) == 1
    trimmed = _trim_draft_state_for_limit(root, cid, state, {confirm["plan_hash"]: receipt})
    assert trimmed["records"] == {} and trimmed["revision"] == 0
    assert state_size(trimmed) < 2 * 1024 * 1024
    assert [item.name for item in (root / VOLUME_DIR).iterdir()] == ["卷-0001.json"]
    archived = _read_archived_records(root, cid)
    assert archived[confirm["plan_hash"]]["draft_revision"] == 3
    write_state(root, DRAFT_FILE, trimmed)

    read_back = send("draft/plans/" + confirm["plan_hash"])
    assert read_back["status"] == "confirmed" and read_back["receipt"]["stage_hash"] == receipt["stage_hash"]
    assert send("draft/plans?status=confirmed")["plans"][0]["plan_hash"] == confirm["plan_hash"]
    storage = send("storage")
    draft = next(item for item in storage["files"] if item["key"] == "draft")
    assert draft["level"] == "normal" and storage["draft_volume_count"] == 1


def test_storage_capacity_reports_warning_and_blocked_levels(flow, env):
    from invoice_hub.services.company_files import STATE_LIMIT_BYTES

    _app, _client, root, _cid, _base = env
    send = flow[0]
    profile_path = root / PROFILE_FILE

    profile_path.write_bytes(b"x" * int(STATE_LIMIT_BYTES * 0.85))
    warning = send("storage")
    profile = next(item for item in warning["files"] if item["key"] == "profile")
    assert warning["max_level"] == "warning" and profile["level"] == "warning"
    assert profile["ratio"] >= 0.8

    profile_path.write_bytes(b"x" * STATE_LIMIT_BYTES)
    blocked = send("storage")
    assert blocked["max_level"] == "blocked"
    assert next(item for item in blocked["files"] if item["key"] == "profile")["level"] == "blocked"


def test_advance_archives_confirmed_records_when_next_state_would_exceed_limit(flow, env, monkeypatch):
    import invoice_hub.services.invoicing_staging as staging

    app, client, root, _cid, base = env
    send, _, req, _ = flow
    real_state_size = staging.state_size

    def fake_state_size(data):
        revisions = {row.get("draft_revision") for row in data.get("records", {}).values()}
        if revisions == {1, 3}:
            return staging.STATE_LIMIT_BYTES + 1
        return real_state_size(data)

    first = stage(flow, number="1" * 20)
    receipt1 = send("draft/confirm", first)["receipt"]
    _write_invoice(root, "开具发票", receipt1["invoice_number"], "2026-07-31", "2.5", "500", "65", spec="14E")
    _sync(app, root / "开具发票")
    view = _read_stock(client, base)
    req.update(revision=view["revision"], source_revision=view["source_revision"])
    req["lines"][0]["quantity"] = "3.0"

    monkeypatch.setattr(staging, "state_size", fake_state_size)
    second_plan = send("draft/plan/preview", req)["plan_hash"]
    response = send("draft/plan", {"plan_hash": second_plan, "request": req, "confirm": True, "draft_revision": 0})
    assert response["status"] == "planned"

    assert [item.name for item in (root / staging.VOLUME_DIR).iterdir()] == ["卷-0001.json"]
    assert staging._read_archived_records(root, _cid)[first["plan_hash"]]["draft_revision"] == 3
    assert staging._read_records(root, _cid)["revision"] == 1
    assert send("draft/plans/" + first["plan_hash"])["status"] == "confirmed"
    assert {item["plan_hash"] for item in send("draft/plans")["plans"]} == {first["plan_hash"], second_plan}


def test_archive_precheck_leaves_no_dirty_volumes_and_rejects_nonterminal_and_symlink_storage(flow, env, monkeypatch):
    import invoice_hub.services.invoicing_staging as staging
    from invoice_hub.services.company_files import write_state

    _app, _client, root, cid, _base = env
    send = flow[0]
    confirm = stage(flow, number="2" * 20)
    receipt = send("draft/confirm", confirm)["receipt"]
    state = staging._read_records(root, cid)

    # If remaining unconfirmed records still exceed 2 MiB, _trim_draft_state_for_limit must
    # fail BEFORE creating VOLUME_DIR or writing any archive volume.
    monkeypatch.setattr(staging, "state_size", lambda _d: staging.STATE_LIMIT_BYTES + 1)
    with pytest.raises(ValueError, match="仍超过 2 MiB"):
        staging._trim_draft_state_for_limit(root, cid, state, {confirm["plan_hash"]: receipt})
    assert not (root / staging.VOLUME_DIR).exists()

    # Mismatched expected_identity must refuse before creating VOLUME_DIR.
    monkeypatch.undo()
    with pytest.raises(ValueError, match="目录身份已变化"):
        staging._trim_draft_state_for_limit(
            root, cid, state, {confirm["plan_hash"]: receipt}, expected_identity=["present", [0, 0]]
        )
    assert not (root / staging.VOLUME_DIR).exists()

    # Non-terminal record inside a history volume must be refused.
    vol_dir = root / staging.VOLUME_DIR
    vol_dir.mkdir()
    non_terminal = dict(state["records"][confirm["plan_hash"]])
    non_terminal["draft_revision"] = 1
    non_terminal["requests"] = non_terminal["requests"][:1]
    non_terminal.pop("verified_hash", None)
    non_terminal.pop("stage", None)
    non_terminal.pop("stage_hash", None)
    non_terminal.pop("checksum", None)
    non_terminal["checksum"] = staging._hash(non_terminal)
    write_state(vol_dir, "卷-0001.json", {
        "version": 1, "revision": 1, "company_id": cid, "records": {confirm["plan_hash"]: non_terminal},
    })
    with pytest.raises(ValueError, match="未终态记录"):
        staging._read_archived_records(root, cid)

    # Storage report must refuse a symlinked state file instead of silently reporting 0 bytes.
    (vol_dir / "卷-0001.json").unlink()
    vol_dir.rmdir()
    outside = root.parent / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    (root / PROFILE_FILE).unlink(missing_ok=True)
    (root / PROFILE_FILE).symlink_to(outside)
    send("storage", status=422)
