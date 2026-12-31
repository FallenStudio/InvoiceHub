"""Bridge between Cost Analysis V2 stock/invoicing estimates and the deterministic invoicing layer (AUTO-05).

Upstream inputs come from ``CostStockInvoicingService._load`` (same immutable company
projection generation as the stock-vs-invoicing main table). Downstream outputs feed:
1. Structured ``invoicehub.invoicing_task_package/1`` JSON for Agent/MCP consumption
   (referencing ``docs/skills/etax-batch-invoice-template/SKILL.md``).
2. In-memory filling of user-supplied blank official e-tax Excel templates
   (``pt:20260401`` batch issue or ``mx;20250501`` blue detail) via
   ``invoice_hub.invoicing.templates``.

Safety invariant: this service is strictly read-only against company files and never
submits, issues, voids or stores official template binaries.
"""
from __future__ import annotations

import base64
import binascii
from decimal import Decimal

from invoice_hub.invoicing.rules import (
    DETAIL_IMPORT_ALLOWED_BUSINESSES,
    BlueDraft,
    DraftLine,
    check_blue_draft,
    draft_totals,
    money,
    normalize_specific_business,
    to_decimal,
)
from invoice_hub.invoicing.templates import (
    MAX_TEMPLATE_BYTES,
    BatchInvoice,
    _is_official_batch_workbook,
    _is_official_detail_workbook,
    _load,
    _validate_official_batch_invoice,
    detect_template_version,
    export_batch_issue,
    export_blue_detail,
)
from invoice_hub.services.company_costs import _hash
from invoice_hub.services.cost_pricing import pricing_date

PACKAGE_SCHEMA = "invoicehub.invoicing_task_package/1"
SKILL_REF = "docs/skills/etax-batch-invoice-template/SKILL.md"
SAFETY_BOUNDARY = "本任务包与导出的模板仅用于前置合规校验与电子税务局人工上传审核，严禁自动点击「发票开具」或「批量开具」。"
TEMPLATE_MODES = ("auto", "batch_issue", "blue_detail")

_ALLOWED_PAYLOAD_FIELDS = {
    "pricing_date", "invoice_type", "price_mode", "serial",
    "buyer_name", "buyer_tax_id", "buyer_is_natural_person",
    "buyer_id_type", "buyer_id_number", "buyer_nationality",
    "buyer_address", "buyer_region", "buyer_detail_address", "buyer_phone",
    "buyer_bank", "buyer_bank_account", "show_buyer_info", "scrap_sale_type",
    "seller_bank", "seller_bank_account", "show_seller_info", "buyer_email",
    "agent_name", "agent_id_type", "agent_id_number", "agent_nationality", "agent_tax_id",
    "payee", "reviewer", "remark",
    "available_credit", "credit_basis", "taxpayer_status", "apply_original_rate",
    "specific_business", "registered_specific_businesses", "specific_elements",
    "differential_tax", "reduced_collection", "tax_service_agency", "tax_service_protocol",
    "coal_calorific_value", "coal_total_sulfur", "coal_volatile_matter", "waive_1pct_reason",
    "extra_elements", "lines",
}
_ALLOWED_LINE_FIELDS = {
    "key", "item_name", "spec", "unit", "tax_code", "rate_kind",
    "quantity", "unit_price", "amount", "tax_rate", "discount_amount",
    "uses_preferential", "preferential_policy", "immediate_refund_type", "coal_type",
}


def _clean_str(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _parse_opt_decimal(value: object, name: str) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return to_decimal(value, name)


def _normalize_rate(raw_rate: object, default_percent: str, rate_kind: str) -> Decimal | None:
    if rate_kind in ("exempt", "non_taxable"):
        return None
    if rate_kind == "zero_rate":
        return Decimal("0")
    if raw_rate is None or (isinstance(raw_rate, str) and not raw_rate.strip()):
        pct = to_decimal(default_percent or "0", "销项税率")
        return pct / Decimal("100")
    val = to_decimal(raw_rate, "税率")
    # Accept either fraction (e.g. "0.13") or percentage number (e.g. "13" for 13%).
    if val >= Decimal("1"):
        val = val / Decimal("100")
    return val


def _expected_tax_amount(amount: Decimal, rate: Decimal | None, rate_kind: str, price_mode: str) -> Decimal:
    if rate_kind != "taxable" or rate is None:
        return Decimal("0.00")
    if price_mode == "tax_inclusive":
        return money(amount * rate / (Decimal("1") + rate))
    return money(amount * rate)


def _recommended_channel(draft: BlueDraft) -> tuple[str, str]:
    if draft.differential_tax or draft.reduced_collection:
        return "controlled_chrome_draft", "差额开具或减按开具不受官方批量导入模板支持，建议走单票受控草稿或人工填开。"
    business = normalize_specific_business(draft.specific_business)
    if draft.extra_elements or business not in DETAIL_IMPORT_ALLOWED_BUSINESSES:
        return "official_batch_template", "含附加要素或仅批量模板支持的特定业务，首选官方批量开票模板（pt:20260401）。"
    return "official_batch_template", "首选官方批量开票模板（pt:20260401）；单张多行明细亦可选官方项目明细导入模板（mx;20250501）。"


class CostInvoicingBridgeService:
    """Assemble verified pre-issuance task packages & official template exports from Cost V2."""

    def __init__(self, stock_service):
        self.stock = stock_service

    def _build_objects(self, company_id: str, body: dict, *, loaded=None) -> tuple[dict, BlueDraft, BatchInvoice, list[dict], dict]:
        if not isinstance(body, dict) or set(body) - _ALLOWED_PAYLOAD_FIELDS:
            unknown = sorted(set(body) - _ALLOWED_PAYLOAD_FIELDS) if isinstance(body, dict) else []
            raise ValueError("待开票请求含未知字段：" + "、".join(unknown) if unknown else "待开票请求格式无效。")

        on = pricing_date(body.get("pricing_date"), default=True)
        # Every split invoice must be priced against the same immutable company view.
        stock_view, snapshot, context = loaded or self.stock._load(company_id, on)
        company = context["company"]
        stock_by_key = {row["key"]: row for row in stock_view["items"]}
        item_by_key = {row["key"]: row for row in snapshot["items"]}

        raw_lines = body.get("lines")
        if not isinstance(raw_lines, list) or not raw_lines or len(raw_lines) > 5000:
            raise ValueError("请至少勾选 1 个品目行（最多 5000 行）。")

        invoice_type = _clean_str(body.get("invoice_type") or "special")
        price_mode = _clean_str(body.get("price_mode") or "tax_exclusive")

        draft_lines: list[DraftLine] = []
        package_lines: list[dict] = []
        stock_warnings: list[dict] = []
        next_line_no = 1

        for idx, raw in enumerate(raw_lines, start=1):
            if not isinstance(raw, dict) or set(raw) - _ALLOWED_LINE_FIELDS:
                raise ValueError(f"第 {idx} 行明细结构或字段无效。")
            key = _clean_str(raw.get("key"))
            stock_row = stock_by_key.get(key)
            snap_item = item_by_key.get(key)
            if stock_row is None or snap_item is None:
                raise ValueError(f"第 {idx} 行品目在当前公司成本快照中不存在或已被排除，请刷新后重试。")

            item_name = _clean_str(raw.get("item_name")) or stock_row["name"]
            spec = _clean_str(raw["spec"]) if "spec" in raw and raw["spec"] is not None else stock_row["spec"]
            unit = _clean_str(raw["unit"]) if "unit" in raw and raw["unit"] is not None else stock_row["unit"]
            tax_code = _clean_str(raw.get("tax_code"))
            rate_kind = _clean_str(raw.get("rate_kind") or "taxable")
            quantity = _parse_opt_decimal(raw.get("quantity"), f"第 {idx} 行数量")
            unit_price = _parse_opt_decimal(raw.get("unit_price"), f"第 {idx} 行单价")
            explicit_amount = _parse_opt_decimal(raw.get("amount"), f"第 {idx} 行金额")
            if quantity is not None and quantity <= 0:
                raise ValueError(f"第 {idx} 行数量须大于 0。")
            if unit_price is not None and unit_price < 0:
                raise ValueError(f"第 {idx} 行单价不能为负数。")

            if explicit_amount is not None:
                amount = money(explicit_amount)
            elif quantity is not None and unit_price is not None:
                amount = money(quantity * unit_price)
            else:
                raise ValueError(f"第 {idx} 行须提供金额，或同时提供数量与单价。")

            tax_rate = _normalize_rate(raw.get("tax_rate"), stock_row["output_tax_rate_percent"], rate_kind)
            tax_amount = _expected_tax_amount(amount, tax_rate, rate_kind, price_mode)

            # Check remaining stock to warn against overselling before invoicing.
            rem_text = stock_row.get("remaining_quantity")
            if quantity is not None and rem_text is not None:
                rem = Decimal(rem_text)
                if quantity > rem:
                    stock_warnings.append({
                        "key": key,
                        "name": stock_row["name"],
                        "spec": stock_row["spec"],
                        "requested_quantity": str(quantity),
                        "remaining_quantity": rem_text,
                        "message": f"{stock_row['name']}（{stock_row['spec'] or '无规格'}）：拟开数量 {quantity} 超过当前剩余未开库存 {rem_text} {unit}。",
                    })

            goods_line_no = next_line_no
            next_line_no += 1
            draft_lines.append(DraftLine(
                line_no=goods_line_no,
                item_name=item_name,
                tax_code=tax_code,
                rate_kind=rate_kind,
                amount=amount,
                tax_amount=tax_amount,
                tax_rate=tax_rate,
                quantity=quantity,
                unit_price=unit_price,
                spec=spec,
                unit=unit,
                preferential_policy=_clean_str(raw.get("preferential_policy")),
                uses_preferential=bool(raw.get("uses_preferential", False)),
                immediate_refund_type=_clean_str(raw.get("immediate_refund_type")),
                coal_type=_clean_str(raw.get("coal_type")),
            ))

            discount = _parse_opt_decimal(raw.get("discount_amount"), f"第 {idx} 行折扣金额")
            if discount is not None and discount != 0:
                if discount < 0:
                    raise ValueError(f"第 {idx} 行折扣金额请填写正数（系统自动折算为折扣行）。")
                disc_amt = -money(discount)
                disc_tax = _expected_tax_amount(disc_amt, tax_rate, rate_kind, price_mode)
                draft_lines.append(DraftLine(
                    line_no=next_line_no,
                    item_name=item_name,
                    tax_code=tax_code,
                    rate_kind=rate_kind,
                    amount=disc_amt,
                    tax_amount=disc_tax,
                    tax_rate=tax_rate,
                    discount_of=goods_line_no,
                ))
                next_line_no += 1

            package_lines.append({
                "key": key,
                "line_no": goods_line_no,
                "item_name": item_name,
                "spec": spec,
                "unit": unit,
                "tax_code": tax_code,
                "rate_kind": rate_kind,
                "quantity": str(quantity) if quantity is not None else None,
                "unit_price": str(unit_price) if unit_price is not None else None,
                "amount": str(amount),
                "tax_rate": str(tax_rate) if tax_rate is not None else "0",
                "tax_amount": str(tax_amount),
                "discount_amount": str(money(discount)) if discount and discount > 0 else None,
                "preferential_policy": _clean_str(raw.get("preferential_policy")),
                "coal_type": _clean_str(raw.get("coal_type")),
                "remaining_quantity": rem_text,
                "closing_weighted_unit_cost": stock_row.get("closing_weighted_unit_cost"),
            })

        available_credit = _parse_opt_decimal(body.get("available_credit"), "当月可用发票额度")
        credit_basis = _clean_str(body.get("credit_basis")) or None
        taxpayer_status = _clean_str(body.get("taxpayer_status")) or None
        if taxpayer_status is None:
            comp_type = _clean_str(company.get("taxpayer_type"))
            if comp_type in ("general", "small_scale", "transfer_registered"):
                taxpayer_status = comp_type

        raw_reg = body.get("registered_specific_businesses") or []
        if not isinstance(raw_reg, list):
            raise ValueError("registered_specific_businesses 须为列表。")
        raw_spec_el = body.get("specific_elements") or {}
        if not isinstance(raw_spec_el, dict):
            raise ValueError("specific_elements 须为对象。")
        raw_extra = body.get("extra_elements") or []
        if not isinstance(raw_extra, list):
            raise ValueError("extra_elements 须为列表。")
        extra_pairs: list[tuple[str, str]] = []
        for entry in raw_extra:
            if isinstance(entry, dict):
                extra_pairs.append((_clean_str(entry.get("name")), _clean_str(entry.get("content"))))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                extra_pairs.append((_clean_str(entry[0]), _clean_str(entry[1])))
            else:
                raise ValueError("extra_elements 每项须为 {name, content} 对象或二元数组。")

        draft = BlueDraft(
            invoice_type=invoice_type,
            price_mode=price_mode,
            lines=tuple(draft_lines),
            available_credit=available_credit,
            credit_basis=credit_basis,
            taxpayer_status=taxpayer_status,
            apply_original_rate=bool(body.get("apply_original_rate", False)),
            specific_business=_clean_str(body.get("specific_business")),
            registered_specific_businesses=frozenset(_clean_str(x) for x in raw_reg if _clean_str(x)),
            specific_elements=dict(raw_spec_el),
            differential_tax=bool(body.get("differential_tax", False)),
            reduced_collection=bool(body.get("reduced_collection", False)),
            tax_service_agency=bool(body.get("tax_service_agency", False)),
            tax_service_protocol=_clean_str(body.get("tax_service_protocol")),
            coal_calorific_value=_clean_str(body.get("coal_calorific_value")),
            coal_total_sulfur=_clean_str(body.get("coal_total_sulfur")),
            coal_volatile_matter=_clean_str(body.get("coal_volatile_matter")),
            waive_1pct_reason=_clean_str(body.get("waive_1pct_reason")),
            extra_elements=tuple(extra_pairs),
        )

        raw_region = body.get("buyer_region") or ("", "", "", "")
        if not isinstance(raw_region, (list, tuple)) or len(raw_region) != 4:
            raise ValueError("buyer_region 须为 4 级省/市/区县/街道数组。")
        buyer_region = tuple(_clean_str(p) for p in raw_region)

        nat = body.get("buyer_is_natural_person")
        if nat is not None and not isinstance(nat, bool):
            raise ValueError("buyer_is_natural_person 须为布尔值或 null。")

        serial = _clean_str(body.get("serial")) or f"INV{on.replace('-', '')}001"
        batch_invoice = BatchInvoice(
            serial=serial,
            buyer_name=_clean_str(body.get("buyer_name")),
            draft=draft,
            buyer_tax_id=_clean_str(body.get("buyer_tax_id")),
            remark=_clean_str(body.get("remark")),
            buyer_is_natural_person=nat,
            buyer_id_type=_clean_str(body.get("buyer_id_type")),
            buyer_id_number=_clean_str(body.get("buyer_id_number")),
            buyer_nationality=_clean_str(body.get("buyer_nationality")),
            buyer_address=_clean_str(body.get("buyer_address")),
            buyer_region=(buyer_region[0], buyer_region[1], buyer_region[2], buyer_region[3]),
            buyer_detail_address=_clean_str(body.get("buyer_detail_address")),
            buyer_phone=_clean_str(body.get("buyer_phone")),
            buyer_bank=_clean_str(body.get("buyer_bank")),
            buyer_bank_account=_clean_str(body.get("buyer_bank_account")),
            show_buyer_info=_clean_str(body.get("show_buyer_info")),
            scrap_sale_type=_clean_str(body.get("scrap_sale_type")),
            seller_bank=_clean_str(body.get("seller_bank")),
            seller_bank_account=_clean_str(body.get("seller_bank_account")),
            show_seller_info=_clean_str(body.get("show_seller_info")),
            buyer_email=_clean_str(body.get("buyer_email")),
            agent_name=_clean_str(body.get("agent_name")),
            agent_id_type=_clean_str(body.get("agent_id_type")),
            agent_id_number=_clean_str(body.get("agent_id_number")),
            agent_nationality=_clean_str(body.get("agent_nationality")),
            agent_tax_id=_clean_str(body.get("agent_tax_id")),
            payee=_clean_str(body.get("payee")),
            reviewer=_clean_str(body.get("reviewer")),
        )

        gate = check_blue_draft(draft)
        batch_findings = _validate_official_batch_invoice(batch_invoice)
        if not batch_invoice.buyer_name:
            from invoice_hub.invoicing.explanations import BLOCK, finding
            batch_findings.insert(0, finding("INV-INPUT", BLOCK, "缺少购买方名称（批量开票必填）。"))

        totals = {k: str(v) for k, v in draft_totals(draft).items()}
        channel, channel_reason = _recommended_channel(draft)
        invoice_doc = {
            "serial": batch_invoice.serial,
            "invoice_type": draft.invoice_type,
            "price_mode": draft.price_mode,
            "buyer_name": batch_invoice.buyer_name,
            "buyer_tax_id": batch_invoice.buyer_tax_id,
            "buyer_is_natural_person": batch_invoice.buyer_is_natural_person,
            "specific_business": normalize_specific_business(draft.specific_business),
            "specific_elements": dict(draft.specific_elements),
            "extra_elements": [{"name": k, "content": v} for k, v in draft.extra_elements],
            "remark": batch_invoice.remark,
            "taxpayer_status": draft.taxpayer_status,
            "credit_basis": draft.credit_basis,
            "available_credit": str(draft.available_credit) if draft.available_credit is not None else None,
            "lines": package_lines,
        }
        package_core = {
            "schema": PACKAGE_SCHEMA,
            "company_id": company_id,
            "pricing_date": on,
            "source_revision": snapshot["revision"],
            "invoice": invoice_doc,
            "totals": totals,
        }
        blocked_any = gate.blocked or any(f.severity == "block" for f in batch_findings)
        package = {
            "ok": True,
            "schema": PACKAGE_SCHEMA,
            "package_hash": _hash(package_core),
            "company_id": company_id,
            "company_name": company.get("name", ""),
            "pricing_date": on,
            "source_revision": snapshot["revision"],
            "recommended_channel": channel,
            "recommended_channel_reason": channel_reason,
            "skill_ref": SKILL_REF,
            "blocked": blocked_any,
            "gate": gate.as_dict(),
            "batch_findings": [f.as_dict() for f in batch_findings],
            "stock_warnings": stock_warnings,
            "totals": totals,
            "invoice": invoice_doc,
            "safety_boundary": SAFETY_BOUNDARY,
        }
        return package, draft, batch_invoice, stock_warnings, snapshot

    def preview(self, company_id: str, body: dict) -> dict:
        if isinstance(body, dict) and "invoices" in body:
            from invoice_hub.services.cost_batches import CostBatchService
            return CostBatchService(self.stock).preview(company_id, body)
        package, _, _, _, _ = self._build_objects(company_id, body)
        return package

    def export_template(self, company_id: str, body: dict) -> tuple[bytes, dict]:
        if not isinstance(body, dict):
            raise ValueError("导出请求须为 JSON 对象。")
        if "request" in body:
            from invoice_hub.services.cost_batches import CostBatchService
            result = CostBatchService(self.stock).export(company_id, body)
            return result.content, result.checklist
        template_b64 = body.get("template_base64")
        template_mode = _clean_str(body.get("template_mode") or "auto")
        if template_mode not in TEMPLATE_MODES:
            raise ValueError("template_mode 须为 auto、batch_issue 或 blue_detail。")
        if not isinstance(template_b64, str) or not template_b64.strip():
            raise ValueError("请提供从电子税务局下载的空白官方模板（template_base64）。")
        try:
            template_bytes = base64.b64decode(template_b64.strip(), validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("模板文件内容不是有效的 Base64 编码。") from None
        if len(template_bytes) > MAX_TEMPLATE_BYTES:
            raise ValueError("模板文件超过 10 MiB，请确认是电税下载的空白模板。")

        payload = {k: v for k, v in body.items() if k not in {"template_base64", "template_mode"}}
        _, draft, batch_invoice, _, _ = self._build_objects(company_id, payload)

        mode = template_mode
        if mode == "auto":
            wb = _load(template_bytes)
            version = detect_template_version(wb)
            if _is_official_detail_workbook(wb, version):
                mode = "blue_detail"
            elif _is_official_batch_workbook(wb, version):
                mode = "batch_issue"
            else:
                mode = "batch_issue" if batch_invoice.buyer_name else "blue_detail"

        if mode == "blue_detail":
            result = export_blue_detail(template_bytes, draft)
        else:
            result = export_batch_issue(template_bytes, [batch_invoice])
        return result.content, result.checklist
