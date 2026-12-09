import pytest

from invoice_hub.services.invoicing_automation import verify_draft_exact_match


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
