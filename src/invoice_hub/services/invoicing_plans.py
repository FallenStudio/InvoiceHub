"""Company-approved inputs and server-computed, single-invoice draft plans."""
from __future__ import annotations

import re
from decimal import localcontext

from invoice_hub.services.company_costs import ITEM_KEY, _conflict, _hash
from invoice_hub.services.cost_invoicing_bridge import CostInvoicingBridgeService
from invoice_hub.services.cost_pricing import decimal_value
from invoice_hub.services.cost_reconciliation import draft_estimate_targets
from invoice_hub.services.cost_records import read_company_state
from invoice_hub.services.invoicing_automation import bind_draft_selections_to_cost_view
from invoice_hub.targets.companies import taxpayer_type_for

PROFILE_FILE = "开票核准档案.json"
MAPPING = {"tax_code", "official_short_cat", "tax_rate"}


def fields(value, required, optional=()):
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - set(optional):
        raise ValueError("请求字段不完整或含未授权字段。")


def text(value, limit=120):
    if (not isinstance(value, str) or not value or value != value.strip() or len(value) > limit
            or not value.isprintable()):
        raise ValueError("文字字段为空、过长或含无效字符。")
    return value


def _buyer_id(value):
    if not re.fullmatch("[0-9A-Z]{15,20}", text(value)):
        raise ValueError("购方税号格式无效。")
    return value


def _mapping(entry):
    fields(entry, set(), MAPPING)
    if not entry:
        raise ValueError("品目映射不能为空。")
    if "tax_code" in entry and not re.fullmatch("[0-9]{19}", text(entry["tax_code"])):
        raise ValueError("税收分类编码须为 19 位数字。")
    if "official_short_cat" in entry and "*" in text(entry["official_short_cat"], 60):
        raise ValueError("官方简称不能包含分隔符。")
    if "tax_rate" in entry and not 0 < decimal_value(entry["tax_rate"], "税率") < 1:
        raise ValueError("请用小数文本填写已复核的应税税率。")


def validate_profile(profile):
    fields(profile, {"buyers", "items"})
    buyers, items = profile["buyers"], profile["items"]
    if not isinstance(buyers, dict) or not isinstance(items, dict) or max(len(buyers), len(items)) > 5000:
        raise ValueError("购方及品目映射须为有界对象。")
    for tax_id, name in buyers.items():
        _buyer_id(tax_id)
        text(name)
    for key, entry in items.items():
        if not isinstance(key, str) or not ITEM_KEY.fullmatch(key):
            raise ValueError("品目标识无效。")
        fields(entry, set(), MAPPING | {"search_alias"})
        if "search_alias" in entry and entry["search_alias"] != "":
            text(entry["search_alias"], 80)
        if "search_alias" not in entry or entry.keys() & MAPPING:
            _mapping({k: entry[k] for k in entry.keys() & MAPPING})


def read_profile(root, company_id):
    state = read_company_state(root, PROFILE_FILE, company_id, "approved")
    if state["revision"] == 0 and not state["approved"]:
        return {"buyers": {}, "items": {}, "revision": 0}
    fields(state["approved"], {"content", "checksum"})
    content = state["approved"]["content"]
    validate_profile(content)
    if state["approved"]["checksum"] != _hash([company_id, state["revision"], content]):
        raise ValueError("核准档案校验失败，保留原文件。")
    return {**content, "revision": state["revision"]}


def profile_candidate(body, current, view):
    fields(body, {"pricing_date", "source_revision", "profile_revision", "buyers", "items"})
    if (type(body["profile_revision"]) is not int or body["profile_revision"] != current["revision"]
            or body["source_revision"] != view["source_revision"] or not view["complete"]):
        raise _conflict("档案或来源已变化，请重新预览。")
    patch = {key: body[key] for key in ("buyers", "items")}
    validate_profile(patch)
    if not patch["buyers"] and not patch["items"]:
        raise ValueError("没有待核准内容。")
    if patch["items"].keys() - {r["key"] for r in view["items"]}:
        raise ValueError("档案品目不在当前公司视图。")
    content = {"buyers": {**current["buyers"], **patch["buyers"]}, "items": dict(current["items"])}
    for key, updates in patch["items"].items():
        previous = current["items"].get(key, {})
        # A new code cannot silently inherit a previous category or rate.
        if "tax_code" in updates and previous.get("tax_code") not in (None, updates["tax_code"]):
            if not MAPPING <= updates.keys():
                raise ValueError("变更编码时须重新核对官方简称和税率。")
        merged = {**previous, **updates}
        if merged.get("search_alias") == "":
            del merged["search_alias"]
        if merged:
            content["items"][key] = merged
        else:
            content["items"].pop(key, None)
    validate_profile(content)
    cid = view["company_id"]
    revision = current["revision"] + 1
    state = {"company_id": cid, "version": 1, "revision": revision,
             "approved": {"content": content, "checksum": _hash([cid, revision, content])}}
    return state, _hash([body, current, state])


def build_plan(stock, context, view, profile, body):
    fields(body, {"revision", "source_revision", "pricing_date", "invoice_type", "price_mode",
                  "buyer_tax_id", "available_credit", "credit_basis", "lines"}, {"buyer_name"})
    if body["invoice_type"] not in ("special", "ordinary") or body["price_mode"] not in ("tax_inclusive", "tax_exclusive"):
        raise ValueError("须明确票种与单价含税口径。")
    if not isinstance(body["lines"], list) or not 1 <= len(body["lines"]) <= 500:
        raise ValueError("拟开明细须为 1 至 500 行。")
    if not decimal_value(body["available_credit"], "可用额度"):
        raise ValueError("可用额度须为正。")
    if body["credit_basis"] not in ("total_with_tax", "amount_without_tax"):
        raise ValueError("请确认额度口径。")
    tax_id = _buyer_id(body["buyer_tax_id"])
    buyer = profile["buyers"].get(tax_id)
    supplements = []
    if buyer is None:
        buyer = text(body.get("buyer_name"))
        supplements.append({"buyer_tax_id": tax_id, "buyer_name": buyer})
    elif "buyer_name" in body and body["buyer_name"] != buyer:
        raise ValueError("购方名称与核准档案不符。")

    selections, mappings = [], []
    for row in body["lines"]:
        fields(row, {"key", "quantity", "unit_price"}, MAPPING | {"override_tax_code"})
        key = text(row["key"])
        # Search aliases never enter legal names, mapping checks or per-ticket overrides.
        approved = {k: v for k, v in profile["items"].get(key, {}).items() if k in MAPPING}
        supplied = {k: row[k] for k in MAPPING if k in row}
        # A deliberate one-invoice correction has a separate review step and
        # does not edit the durable mapping. Never inherit the old code's rate.
        if "override_tax_code" in row:
            if (row["override_tax_code"] is not True or "tax_code" not in approved
                    or supplied.keys() != MAPPING or supplied["tax_code"] == approved["tax_code"]):
                raise ValueError("单票改码须明确指定新编码、官方简称和税率。")
            supplements.append({"key": key, "previous": approved, "override": supplied})
            approved = supplied
        if any(k in approved and v != approved[k] for k, v in supplied.items()):
            raise ValueError("逐票补充不能覆盖已核准品目。")
        missing = MAPPING - approved.keys()
        if missing - supplied.keys():
            raise ValueError("请补齐品目编码、官方简称与税率并逐票复核。")
        if missing:
            supplements.append({"key": key, **{k: supplied[k] for k in sorted(missing)}})
        mapping = {**supplied, **approved}
        _mapping(mapping)
        mappings.append(mapping)
        if not decimal_value(row["unit_price"], "单价") or not decimal_value(row["quantity"], "数量"):
            raise ValueError("单价和数量须为正。")
        selections.append({"key": key, "quantity": row["quantity"]})
    bound = bind_draft_selections_to_cost_view(
        view, selections, expected_revision=body["revision"], expected_source_revision=body["source_revision"],
    )
    draft_estimate_targets(view, {s["key"]: s["quantity"] for s in selections})
    on = view["pricing_date"]
    taxpayer = taxpayer_type_for(context["company"]["taxpayer_periods"], on[:7])
    if not taxpayer:
        raise ValueError("请先核对开票期间的纳税人身份。")
    # Only pricing inputs cross into AUTO-05. Identity, amount, tax and totals
    # come back from the same company snapshot and deterministic blue-invoice gate.
    lines = [{**s, "unit_price": r["unit_price"], "tax_code": m["tax_code"], "tax_rate": m["tax_rate"]}
             for s, r, m in zip(selections, body["lines"], mappings, strict=True)]
    request = {k: text(body[k]) for k in ("invoice_type", "price_mode", "available_credit", "credit_basis")}
    with localcontext() as ctx:
        ctx.prec = 60
        package = CostInvoicingBridgeService(stock).preview(view["company_id"], {
            **request, "pricing_date": on, "taxpayer_status": taxpayer, "buyer_name": buyer,
            "buyer_tax_id": tax_id, "lines": lines,
        })
    if package["source_revision"] != view["source_revision"]:
        raise _conflict()
    if package["blocked"]:
        messages = [f["message"] for f in package["gate"]["findings"] + package["batch_findings"]
                    if f["severity"] == "block"]
        raise ValueError("开票预检未通过。" + " ".join(messages[:3]))
    expected = []
    for row, mapped, source in zip(package["invoice"]["lines"], mappings, bound["lines"], strict=True):
        if any(row[k] != source[k] for k in ("item_name", "spec", "unit")):
            raise _conflict()
        if not decimal_value(row["amount"], "金额"):
            raise ValueError("行金额必须大于零。")
        expected.append({**{k: row[k] for k in ("key", "item_name", "spec", "unit", "quantity", "unit_price",
                                               "amount", "tax_amount", "tax_code", "tax_rate")},
                         "official_short_cat": mapped["official_short_cat"]})
    decimal_value(package["totals"]["total_with_tax"], "价税合计")
    return {**request, "company_id": view["company_id"], "pricing_date": on, "buyer_tax_id": tax_id,
            "buyer_name": buyer, "revision": view["revision"], "source_revision": view["source_revision"],
            "profile_revision": profile["revision"], "taxpayer_status": taxpayer, "supplements": supplements,
            "lines": expected, "totals": package["totals"], "gate": package["gate"]}
