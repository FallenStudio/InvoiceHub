import pytest

from invoice_hub.services.invoicing_automation import (
    bind_draft_selections_to_cost_view,
    InvoicingAutomationService,
    verify_draft_exact_match,
)


def expected_line(**changes):
    return {
        "official_short_cat": "建筑服务",
        "item_name": "安装服务",
        "spec": "DN50",
        "unit": "项",
        "unit_price": "100.00",
        "quantity": "2",
        "amount": "200.00",
    } | changes


def actual_line(**changes):
    return {
        "name": "*建筑服务*安装服务",
        "spec": "DN50",
        "unit": "项",
        "unit_price": "100.00",
        "quantity": "2",
        "amount": "200.00",
    } | changes


def test_verify_draft_exact_match_accepts_only_exact_identity_and_cent_tolerance():
    result = verify_draft_exact_match(
        [expected_line()], [actual_line(unit_price="100.01", amount="200.01")],
        expected_total="200.00", actual_total="200.01",
    )
    assert result == {"ok": True, "tolerance": "0.01", "differences": []}


def test_verify_draft_exact_match_rejects_substring_names_even_if_amounts_match():
    result = verify_draft_exact_match(
        [expected_line()], [actual_line(name="*建筑服务*安装服务及材料")],
        expected_total="200.00", actual_total="200.00",
    )
    assert result["ok"] is False
    assert result["differences"][0]["code"] == "name_mismatch"


def test_verify_draft_exact_match_checks_all_fields_counts_and_total():
    result = verify_draft_exact_match(
        [expected_line()], [actual_line(spec="DN40", unit="套", quantity="2.02")],
        expected_total="200.00", actual_total="200.02",
    )
    assert [item["code"] for item in result["differences"]] == [
        "spec_mismatch", "unit_mismatch", "quantity_mismatch", "total_mismatch",
    ]
    count = verify_draft_exact_match(
        [expected_line()], [actual_line(), actual_line()],
        expected_total="200.00", actual_total="400.00",
    )
    assert count["differences"][0]["code"] == "line_count_mismatch"
    with pytest.raises(ValueError, match="1–500 行"):
        verify_draft_exact_match([], [], expected_total="0", actual_total="0")
    with pytest.raises(ValueError, match="超出支持的十进制范围"):
        verify_draft_exact_match([expected_line()], [actual_line(unit_price="NaN")],
                                 expected_total="200", actual_total="200")


def cost_view(*, state="unissued", remaining="6", purchased="6", revision=3, source_revision="abc"):
    return {
        "ok": True, "complete": True, "company_id": "company-1",
        "pricing_date": "2026-12-01", "revision": revision,
        "source_revision": source_revision,
        "items": [{
            "key": "goods-1", "name": "水泥", "spec": "P.O 42.5", "unit": "吨",
            "remaining_quantity": remaining, "purchase_quantity": purchased,
            "state": state, "highlight_danger": False,
        }],
    }


def test_cost_bound_draft_selection_uses_server_identity_and_revision():
    result = bind_draft_selections_to_cost_view(
        cost_view(), [{"key": "goods-1", "quantity": "2.5"}],
        expected_revision=3, expected_source_revision="abc",
    )
    assert result["company_id"] == "company-1"
    assert result["revision"] == 3
    assert result["lines"] == [{
        "source_key": "goods-1", "item_name": "水泥", "spec": "P.O 42.5",
        "unit": "吨", "quantity": "2.5", "available_quantity": "6",
    }]


def test_cost_bound_draft_selection_rejects_stale_or_unsafe_rows():
    with pytest.raises(ValueError, match="版本已变化"):
        bind_draft_selections_to_cost_view(
            cost_view(), [{"key": "goods-1", "quantity": "1"}],
            expected_revision=2, expected_source_revision="abc",
        )
    with pytest.raises(ValueError, match="拟开数量"):
        bind_draft_selections_to_cost_view(
            cost_view(remaining="1"), [{"key": "goods-1", "quantity": "2"}],
            expected_revision=3, expected_source_revision="abc",
        )
    with pytest.raises(ValueError, match="差异/异常状态"):
        bind_draft_selections_to_cost_view(
            cost_view(state="oversold"), [{"key": "goods-1", "quantity": "1"}],
            expected_revision=3, expected_source_revision="abc",
        )
    with pytest.raises(ValueError, match="只能包含品目标识"):
        bind_draft_selections_to_cost_view(
            cost_view(), [{"key": "goods-1", "quantity": "1", "item_name": "伪造"}],
            expected_revision=3, expected_source_revision="abc",
        )


def test_manual_estimate_is_not_subtracted_twice_from_available_quantity():
    result = bind_draft_selections_to_cost_view(
        cost_view(state="estimate_only", remaining="1", purchased="6"),
        [{"key": "goods-1", "quantity": "4"}],
        expected_revision=3, expected_source_revision="abc",
    )
    assert result["lines"][0]["available_quantity"] == "6"


def test_invoicing_service_reads_cost08_from_server_facade():
    class StockService:
        def __init__(self):
            self.calls = []

        def read(self, company_id, *, on):
            self.calls.append((company_id, on))
            return cost_view()

    stock = StockService()
    result = InvoicingAutomationService(stock).prepare_cost_bound_selections(
        "company-1", [{"key": "goods-1", "quantity": "2"}],
        revision=3, source_revision="abc", pricing_date="2026-12-01",
    )
    assert stock.calls == [("company-1", "2026-12-01")]
    assert result["lines"][0]["item_name"] == "水泥"


@pytest.mark.parametrize("quantity", [False, None, 1.25, "1e99999999", "0", "-1", "0.000000001", "NaN"])
def test_draft_selection_rejects_lossy_or_invalid_quantity(quantity):
    with pytest.raises(ValueError):
        bind_draft_selections_to_cost_view(
            cost_view(), [{"key": "goods-1", "quantity": quantity}],
            expected_revision=3, expected_source_revision="abc",
        )


def test_draft_selection_rejects_ambiguous_or_unavailable_items():
    view = cost_view()
    row = {"key": "goods-1", "quantity": 1}
    for source, selections in (
        (view, []), (view, [row, row]), (view, [dict(row, key="unknown")]),
        (dict(view, items=view["items"] * 2), [row]), (dict(view, complete=False), [row]),
        (dict(view, items=[dict(view["items"][0], highlight_danger=True)]), [row]),
    ):
        with pytest.raises(ValueError):
            bind_draft_selections_to_cost_view(
                source, selections, expected_revision=3, expected_source_revision="abc",
            )


@pytest.mark.parametrize("company, on", [("other", "2026-12-01"), ("company-1", "2026-12-02")])
def test_draft_service_rejects_wrong_company_or_cutoff(company, on):
    class Stock:
        def read(self, company_id, *, on):
            return cost_view()

    with pytest.raises(ValueError, match="不匹配"):
        InvoicingAutomationService(Stock()).prepare_cost_bound_selections(
            company, [{"key": "goods-1", "quantity": 1}],
            revision=3, source_revision="abc", pricing_date=on,
        )
