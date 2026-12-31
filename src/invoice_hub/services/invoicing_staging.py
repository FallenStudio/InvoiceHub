"""Local company workflow: reviewed plan -> read-back -> issued evidence -> COST-08 receipt."""
from __future__ import annotations

import re
import stat
from decimal import Decimal, localcontext
from pathlib import Path

from invoice_hub.services.company_costs import PRICING_LOCK, _conflict, _hash
from invoice_hub.services.company_directory_guard import (
    create_empty_subdir,
    directory_entry,
)
from invoice_hub.services.company_files import (
    STATE_LIMIT_BYTES,
    STATE_WARNING_RATIO,
    capacity_level,
    state_size,
    write_state,
)
from invoice_hub.services.company_registry import CompanyRegistryError
from invoice_hub.services.cost_pricing import decimal_text, decimal_value, pricing_date
from invoice_hub.services.cost_reconciliation import (
    STOCK_INVOICING_FILE,
    draft_receipts,
)
from invoice_hub.services.cost_records import HASH, read_company_state
from invoice_hub.services.invoicing_automation import verify_draft_exact_match
from invoice_hub.services.invoicing_plans import (
    PROFILE_FILE,
    build_plan,
    fields,
    profile_candidate,
    read_profile,
    text,
)

DRAFT_FILE = "开票草稿暂存.json"
VOLUME_DIR = "开票草稿暂存.历史"
VOLUME_FILE = re.compile(r"^卷-(\d{4,})\.json$", re.ASCII)
STEPS = ("planned", "verified", "staged", "confirmed")
IDENTITY = {"buyer_name", "buyer_tax_id", "invoice_type", "price_mode"}
ACTUAL = {"name", "spec", "unit", "tax_code", "tax_rate", "quantity", "unit_price", "amount", "tax_amount"}


def _digest(value):
    if not isinstance(value, str) or not HASH.fullmatch(value):
        raise ValueError("计划标识无效。")
    return value


def _draft_revision_total(records):
    return sum(r.get("draft_revision", 0) for r in records.values()
               if isinstance(r, dict) and type(r.get("draft_revision")) is int)


def _validate_records(cid, records):
    for digest, row in records.items():
        _digest(digest)
        revision = row["draft_revision"]
        if type(revision) is not int or revision not in (1, 2, 3):
            raise ValueError
        required = {"plan", "draft_revision", "checksum", "requests"}
        plan = row["plan"]
        fields(plan, IDENTITY | {"company_id", "pricing_date", "revision", "source_revision",
                                 "profile_revision", "taxpayer_status", "available_credit", "credit_basis",
                                 "supplements", "lines", "totals", "gate"})
        if not isinstance(plan["lines"], list) or not 1 <= len(plan["lines"]) <= 500:
            raise ValueError
        for line in plan["lines"]:
            fields(line, (ACTUAL - {"name"}) | {"key", "item_name", "official_short_cat"})
            decimal_value(line["quantity"])
        if revision >= 2:
            required.add("verified_hash")
            _digest(row["verified_hash"])
        if revision == 3:
            required.update({"stage", "stage_hash"})
            fields(row["stage"], {"invoice_number", "invoice_date", "actual", "source", "gross_unit_prices"})
            if row["stage_hash"] != _hash([digest, row["stage"]]):
                raise ValueError
        fields(row, required)
        if (row["plan"]["company_id"] != cid or digest != _hash(row["plan"])
                or not isinstance(row["requests"], list) or len(row["requests"]) != revision
                or row["checksum"] != _hash({k: v for k, v in row.items() if k != "checksum"})):
            raise ValueError


def _read_records(root, cid):
    state = read_company_state(root, DRAFT_FILE, cid, "records")
    if state["revision"] != _draft_revision_total(state["records"]):
        raise ValueError("草稿版本不一致，请核对原文件。")
    try:
        _validate_records(cid, state["records"])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("草稿暂存内容或校验损坏，保留原文件。") from exc
    return state


def _is_link_or_junction(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return stat.S_ISLNK(info.st_mode) or (hasattr(path, "is_junction") and path.is_junction())


def _volume_names(root):
    directory = Path(root) / VOLUME_DIR
    entry = directory_entry(directory)
    if entry[0] == "missing":
        return []
    if entry[0] != "present":
        raise ValueError("草稿历史分卷目录不可用，请核对原文件。")
    names = sorted(item.name for item in directory.iterdir() if VOLUME_FILE.fullmatch(item.name))
    for name in names:
        candidate = directory / name
        if _is_link_or_junction(candidate):
            raise ValueError("草稿历史分卷含非普通文件，请核对原文件。")
        try:
            info = candidate.lstat()
        except OSError as exc:
            raise ValueError("草稿历史分卷不可读，请核对原文件。") from exc
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("草稿历史分卷含非普通文件，请核对原文件。")
    return names


def _read_archived_records(root, cid):
    """Confirmed terminal drafts moved out of the active 2 MiB file, by 卷-NNNN.json."""
    records = {}
    for name in _volume_names(root):
        state = read_company_state(root, f"{VOLUME_DIR}/{name}", cid, "records")
        if state["revision"] != _draft_revision_total(state["records"]):
            raise ValueError("草稿历史分卷版本不一致，请核对原文件。")
        try:
            _validate_records(cid, state["records"])
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError("草稿历史分卷内容或校验损坏，保留原文件。") from exc
        for digest, row in state["records"].items():
            # Archive volumes only hold confirmed terminal drafts (draft_revision == 3);
            # non-terminal rows would desynchronize active file revision sums on advance().
            if row.get("draft_revision") != 3:
                raise ValueError("草稿历史分卷含未终态记录，请核对原文件。")
            if digest in records:
                raise ValueError("草稿历史分卷出现重复计划，请核对原文件。")
            records[digest] = row
    return records


def _plan_archive_volumes(cid: str, records: dict[str, dict], start_number: int) -> list[tuple[str, dict]]:
    """Plan all size-bounded volume payloads in memory before touching disk."""
    planned: list[tuple[str, dict]] = []
    number = start_number
    pending: dict[str, dict] = {}
    for digest, row in sorted(records.items()):
        candidate = {**pending, digest: row}
        candidate_state = {
            "version": 1,
            "revision": _draft_revision_total(candidate),
            "company_id": cid,
            "records": candidate,
        }
        if state_size(candidate_state) > STATE_LIMIT_BYTES:
            if not pending:
                raise ValueError("单条草稿记录已超过 2 MiB 上限，无法归档。")
            number += 1
            planned.append((
                f"卷-{number:04d}.json",
                {
                    "version": 1,
                    "revision": _draft_revision_total(pending),
                    "company_id": cid,
                    "records": pending,
                },
            ))
            pending = {digest: row}
            single_state = {
                "version": 1,
                "revision": _draft_revision_total(pending),
                "company_id": cid,
                "records": pending,
            }
            if state_size(single_state) > STATE_LIMIT_BYTES:
                raise ValueError("单条草稿记录已超过 2 MiB 上限，无法归档。")
        else:
            pending = candidate
    if pending:
        number += 1
        planned.append((
            f"卷-{number:04d}.json",
            {
                "version": 1,
                "revision": _draft_revision_total(pending),
                "company_id": cid,
                "records": pending,
            },
        ))
    return planned


def _write_archive_volumes(root, cid, records, *, expected_identity):
    """Write confirmed drafts into fresh, size-bounded volume files bound to verified directory identity."""
    root_path = Path(root)
    if expected_identity is not None and directory_entry(root_path) != expected_identity:
        raise ValueError("公司目录身份已变化，未归档。")
    directory = root_path / VOLUME_DIR
    dir_entry = directory_entry(directory)
    if dir_entry[0] == "missing":
        root_identity = expected_identity if expected_identity is not None else directory_entry(root_path)
        if root_identity[0] != "present":
            raise ValueError("公司目录不可用，未归档。")
        create_empty_subdir(root_path, VOLUME_DIR, {".": root_identity, VOLUME_DIR: ["missing", None]})
        dir_entry = directory_entry(directory)
    if dir_entry[0] != "present":
        raise ValueError("草稿历史分卷目录不可用，请核对原文件。")
    numbers: list[int] = []
    for name in _volume_names(root_path):
        matched = VOLUME_FILE.fullmatch(name)
        if matched is not None:
            numbers.append(int(matched.group(1)))
    planned = _plan_archive_volumes(cid, records, max(numbers, default=0))
    created: list[Path] = []
    try:
        for vol_name, payload in planned:
            write_state(directory, vol_name, payload, expected_identity=dir_entry)
            created.append(directory / vol_name)
            if read_company_state(root_path, f"{VOLUME_DIR}/{vol_name}", cid, "records") != payload:
                raise _conflict("草稿历史分卷写入后读回核对不一致，请人工核对原文件。")
    except Exception:
        # Roll back only fresh volumes written in this failed archive attempt so no dirty partial volumes remain.
        for path in reversed(created):
            try:
                if not _is_link_or_junction(path):
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _trim_draft_state_for_limit(root, cid, state, receipts, *, expected_identity=None):
    """Move confirmed terminal drafts into history volumes so a new state can fit in 2 MiB."""
    confirmed = {
        digest: row for digest, row in state["records"].items()
        if row.get("draft_revision") == 3
        and (receipt := receipts.get(digest))
        and receipt.get("stage_hash") == row.get("stage_hash")
    }
    if not confirmed:
        raise ValueError("草稿暂存已超过 2 MiB 上限，且没有已确认可归档的记录；请先核对或确认已有计划。")
    # Pre-check the post-trim active state size BEFORE creating or writing any history volume,
    # so unconfirmed drafts exceeding 2 MiB fail cleanly without leaving orphaned archive files.
    remaining = {digest: row for digest, row in state["records"].items() if digest not in confirmed}
    trimmed = {**state, "records": remaining, "revision": _draft_revision_total(remaining)}
    if state_size(trimmed) > STATE_LIMIT_BYTES:
        raise ValueError("已确认草稿归档后仍超过 2 MiB 上限，请整理暂存。")
    archived = _read_archived_records(root, cid)
    for digest, row in confirmed.items():
        if digest in archived and archived[digest] != row:
            raise ValueError("活动暂存与历史分卷同计划内容不一致，已拒绝归档并保留原文件。")
    new_records = {digest: row for digest, row in confirmed.items() if digest not in archived}
    if new_records:
        _write_archive_volumes(root, cid, new_records, expected_identity=expected_identity)
    return trimmed


def _compare(plan, actual):
    fields(actual, IDENTITY | {"lines", "total_with_tax"})
    for key in sorted(IDENTITY):
        if actual[key] != plan[key]:
            raise ValueError(f"读回字段 {key} 与计划不符。")
    rows = actual["lines"]
    if not isinstance(rows, list) or len(rows) != len(plan["lines"]):
        raise ValueError("读回行数不符。")
    decimal_value(actual["total_with_tax"], "价税合计")
    for index, (want, got) in enumerate(zip(plan["lines"], rows, strict=True), 1):
        fields(got, ACTUAL)
        for key in ("unit_price", "quantity", "amount", "tax_rate", "tax_amount"):
            decimal_value(got[key], key)
        # The reviewed plan already fixes each line's tax to cents. A gross
        # match can hide offsetting tax shifts, so neither verify nor stage
        # applies the generic 0.01 read-back tolerance to tax_amount.
        if (want["tax_code"] != got["tax_code"] or Decimal(want["tax_rate"]) != Decimal(got["tax_rate"])
                or Decimal(want["tax_amount"]) != Decimal(got["tax_amount"])):
            raise ValueError(f"第 {index} 行税收编码、税率或税额不符。")
        if any(Decimal(got[k]) <= 0 for k in ("quantity", "unit_price", "amount")):
            raise ValueError("读回的数量、单价与金额须为正。")
    result = verify_draft_exact_match(plan["lines"], rows, expected_total=plan["totals"]["total_with_tax"],
                                      actual_total=actual["total_with_tax"])
    if not result["ok"]:
        diff = result["differences"][0]
        raise ValueError(f"读回与计划不符，行 {diff.get('line', '合计')}，{diff['code']}。")


def _stage(plan, issued):
    fields(issued, {"invoice_number", "invoice_date", "actual"})
    if not re.fullmatch("[0-9]{20}", text(issued["invoice_number"])):
        raise ValueError("请提供已开数电票的 20 位票号。")
    if pricing_date(issued["invoice_date"]) != plan["pricing_date"]:
        raise _conflict("开票日期与计划截止日不同，请重新核对。")
    actual = issued["actual"]
    _compare(plan, actual)
    prices = []
    gross = Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 50
        for expected, line in zip(plan["lines"], actual["lines"], strict=True):
            # A cent tolerance is useful for displaying a draft difference, but
            # allowing it to change physical quantities would corrupt reconciliation.
            qty = Decimal(line["quantity"])
            if qty != Decimal(expected["quantity"]):
                raise ValueError("实开数量须与计划完全一致。")
            amount = Decimal(line["amount"])
            if actual["price_mode"] == "tax_exclusive":
                amount += Decimal(line["tax_amount"])
            gross += amount
            prices.append(decimal_text(amount / qty))
    if gross != Decimal(actual["total_with_tax"]):
        raise ValueError("实开明细与价税合计不守恒。")
    return {**issued, "gross_unit_prices": prices, "source": "manual_issued_preview"}


def _result(digest, row, receipt=None, *, changed=False):
    if receipt and receipt["stage_hash"] != row.get("stage_hash"):
        raise _conflict("已确认回执与暂存不一致，请人工核对。")
    revision = 4 if receipt else row["draft_revision"]
    return {"ok": True, "changed": changed, "plan_hash": digest, "draft_revision": revision,
            "status": STEPS[revision - 1], "plan": row["plan"], "stage": row.get("stage"),
            "stage_hash": row.get("stage_hash"), "receipt": receipt}


def sales_candidates(row: dict, sales: list[dict]) -> list[dict]:
    """Explain projected evidence only. A projection lacks buyer tax ID and cannot replace read-back."""
    plan = row["plan"]
    number = row.get("stage", {}).get("invoice_number")
    tickets: dict[str, list] = {}
    for line in sales:
        key = str(line.get("发票号码") or "").strip()
        if key and (not number or number == key):
            tickets.setdefault(key, []).append(line)
    result = []
    for key, lines in tickets.items():
        if not number and not any(line.get("购买方") == plan["buyer_name"] and
                                  line.get("开票日期") == plan["pricing_date"] for line in lines):
            continue
        differences = []
        if len(lines) != len(plan["lines"]):
            differences.append("行数")
        if any(line.get("购买方") != plan["buyer_name"] for line in lines):
            differences.append("购方")
        if any(line.get("开票日期") != plan["pricing_date"] for line in lines):
            differences.append("日期")
        for idx, (actual, expected) in enumerate(zip(lines, plan["lines"], strict=False), 1):
            for column, field in (("内部项目名称", "item_name"), ("规格型号", "spec"), ("单位", "unit")):
                if str(actual.get(column) or "") != expected[field]:
                    differences.append(f"第{idx}行{column}")
            for column, field in (("数量", "quantity"), ("税金", "tax_amount"), ("金额(除税)", "amount")):
                try:
                    value = Decimal(str(actual.get(column)))
                    if column == "金额(除税)" and plan["price_mode"] == "tax_inclusive":
                        value += Decimal(str(actual.get("税金")))
                    if value.is_finite() and value == Decimal(expected[field]):
                        continue
                except ArithmeticError:
                    pass
                differences.append(f"第{idx}行{column}")
        result.append({"number": key, "date": lines[0].get("开票日期"), "buyer": lines[0].get("购买方"),
                       "differences": differences, "lines": [{k: str(line.get(k) or "") for k in
                       ("内部项目名称", "规格型号", "单位", "数量", "税金", "金额(除税)")} for line in lines]})
    return result


class InvoiceDraftService:
    def __init__(self, stock):
        self.stock = stock
        self.pricing = stock.pricing

    def _root(self, cid):
        views = self.pricing.views
        views.require_local_source(cid)
        return views._company_root(views._registry.get_company(cid)["company"])

    def _load(self, cid, on):
        root = self._root(cid)
        view, snapshot, context = self.stock._load(cid, pricing_date(on))
        if context["root"] != root or context["binding_key"] or view["company_id"] != cid or not view["complete"]:
            raise _conflict("本地公司或来源不可用，请重新读取。")
        return view, snapshot, context

    def profile(self, cid, body=None, *, save=False):
        with PRICING_LOCK:
            if body is None:
                return {"ok": True, **read_profile(self._root(cid), cid)}
            body = dict(body)
            if save:
                digest = body.pop("preview_hash", None)
                if body.pop("confirm", None) is not True:
                    raise ValueError("请明确确认档案变更。")
            view, snapshot, context = self._load(cid, body.get("pricing_date"))
            root = context["root"]
            current = read_profile(root, cid)
            candidate, preview = profile_candidate(body, current, view)
            if not save:
                return {"ok": True, "preview_hash": preview, "previous": current, "profile": candidate["approved"]["content"]}
            with self.pricing._manual_write(context, root / PROFILE_FILE, snapshot["revision"]) as identity:
                if digest != preview or current != read_profile(root, cid):
                    raise _conflict("核准档案已变化。")
                write_state(root, PROFILE_FILE, candidate, expected_identity=identity)
                saved = read_profile(root, cid)
                if saved != {**candidate["approved"]["content"], "revision": candidate["revision"]}:
                    raise _conflict("档案保存结果未知，请查询。")
                return {"ok": True, **saved}

    def preview(self, cid, body):
        with PRICING_LOCK:
            view, _, context = self._load(cid, body.get("pricing_date"))
            plan = build_plan(self.stock, context, view, read_profile(context["root"], cid), body)
            return {"ok": True, "plan_hash": _hash(plan), "plan": plan}

    def _records(self, cid):
        # Receipts must remain queryable even if the invoice directory has
        # subsequently changed. Never reapply a command to discover its result.
        root = self._root(cid)
        state = _read_records(root, cid)
        archived = _read_archived_records(root, cid)
        for digest, row in state["records"].items():
            if digest in archived and archived[digest] != row:
                raise ValueError("活动暂存与历史分卷同计划内容不一致，请人工核对原文件。")
        merged = {**state, "records": {**archived, **state["records"]}}
        stock = self.stock._state({"root": root, "company": {"id": cid}})
        receipts = draft_receipts(stock["stock_invoicing"])
        if receipts.keys() - merged["records"].keys():
            raise _conflict("确认回执缺少对应的暂存记录，请人工核对。")
        return merged, receipts

    def _lookup(self, cid, digest):
        _digest(digest)
        state, receipts = self._records(cid)
        return state, state["records"].get(digest), receipts.get(digest)

    def _current_sales(self, cid):
        context = self.pricing._context(cid)
        if context["binding_key"] or context["sources"]["output"]["freshness"]["state"] != "fresh":
            raise _conflict("请先更新本地销项汇总，再核对实票。")
        version = self.pricing._fingerprint(context)
        sales = self.pricing._input_rows(context, "output")["detail_rows"]
        after = self.pricing._context(cid)
        if version != self.pricing._fingerprint(after) or after["sources"]["output"]["freshness"]["state"] != "fresh":
            raise _conflict("来源已变化，请重读。")
        return sales

    def list_plans(self, cid, status=None, *, with_sales=False):
        if status is not None and status not in STEPS:
            raise ValueError("草稿状态须为 planned、verified、staged 或 confirmed。")
        with PRICING_LOCK:
            state, receipts = self._records(cid)
            plans = []
            # Index once for the whole company. A missing projection must never
            # hide the plans needed to recover an uncertain write.
            by_party: dict[tuple, set[str]] = {}
            numbers: set[str] = set()
            unavailable = False
            if with_sales and state["records"]:
                try:
                    for sale in self._current_sales(cid):
                        number = str(sale.get("发票号码") or "").strip()
                        if number:
                            numbers.add(number)
                            pair = (sale.get("购买方"), sale.get("开票日期"))
                            by_party.setdefault(pair, set()).add(number)
                except (CompanyRegistryError, OSError, ValueError):
                    unavailable = True
            for digest, row in state["records"].items():
                # Confirmation lives only in COST-08. Resolve it before filtering
                # so a lost confirm response never resurfaces as a staged draft.
                result = _result(digest, row, receipts.get(digest))
                if status is not None and status != result["status"]:
                    continue
                plan = result["plan"]
                plans.append({
                    **{k: result[k] for k in ("plan_hash", "status", "draft_revision", "stage_hash")},
                    **{k: plan[k] for k in ("pricing_date", "buyer_tax_id", "buyer_name",
                                            "invoice_type", "price_mode", "totals")},
                    "line_count": len(plan["lines"]),
                    "invoice_number": result["stage"]["invoice_number"] if result["stage"] else None,
                    "confirmed": result["receipt"] is not None,
                })
                if with_sales:
                    number = plans[-1]["invoice_number"]
                    tickets = ({number} & numbers if number else
                               by_party.get((plan["buyer_name"], plan["pricing_date"]), set()))
                    plans[-1]["candidate_numbers"] = None if unavailable else sorted(tickets)
            plans.sort(key=lambda p: (p["pricing_date"], p["plan_hash"]), reverse=True)
            return {"ok": True, "company_id": cid, "plans": plans}

    def read(self, cid, digest):
        with PRICING_LOCK:
            _, row, receipt = self._lookup(cid, digest)
            if not row:
                raise CompanyRegistryError("DRAFT_NOT_FOUND", "草稿计划不存在。", status_code=404)
            return _result(digest, row, receipt)

    def candidates(self, cid, digest):
        with PRICING_LOCK:
            _, row, _ = self._lookup(cid, digest)
            if not row:
                raise CompanyRegistryError("DRAFT_NOT_FOUND", "草稿计划不存在。", status_code=404)
            items = sales_candidates(row, self._current_sales(cid))
            return {"company_id": cid, "plan_hash": digest, "items": items}

    def advance(self, cid, action, body):
        step = {"plan": 0, "verify": 1, "stage": 2, "confirm": 3}[action]
        required = ({"request", "confirm"}, {"actual"}, {"issued"}, {"stage_hash", "confirm"})[step]
        fields(body, required | {"plan_hash", "draft_revision"}, {"confirm_supplements"} if not step else ())
        digest = _digest(body["plan_hash"])
        if type(body["draft_revision"]) is not int or body["draft_revision"] != step:
            raise _conflict("草稿阶段版本不符，请查询当前状态。")
        if step in (0, 3) and body["confirm"] is not True:
            raise ValueError("请明确确认本次操作。")
        request_hash = _hash(body)
        with PRICING_LOCK:
            root = self._root(cid)
            active_state = _read_records(root, cid)
            state, receipts = self._records(cid)
            row = state["records"].get(digest)
            receipt = receipts.get(digest)
            if row and row["draft_revision"] > step:
                if row["requests"][step] != request_hash:
                    raise _conflict("该阶段已处理其他内容，请查询原回执。")
                return _result(digest, row, receipt)
            if (row is None and step != 0) or (row is not None and row["draft_revision"] != step):
                raise _conflict("草稿阶段未就绪，请先查询。")
            if step == 3:
                if body["stage_hash"] != row["stage_hash"]:
                    raise _conflict("请重新核对回采内容。")
                if receipt:
                    return _result(digest, row, receipt)
            inputs = row["plan"] if row else body["request"]
            if not isinstance(inputs, dict):
                raise ValueError("计划请求格式无效。")
            view, snapshot, context = self._load(cid, inputs.get("pricing_date"))
            root = context["root"]
            profile = read_profile(root, cid)
            if not step:
                plan = build_plan(self.stock, context, view, profile, inputs)
                if _hash(plan) != digest:
                    raise _conflict("计划已变化，请重新预览。")
                if plan["supplements"] and body.get("confirm_supplements") is not True:
                    raise ValueError("逐票补充的购方或编码信息须单独复核确认。")
                row = {"plan": plan, "requests": []}
            else:
                if (inputs["source_revision"] != view["source_revision"] or inputs["revision"] != view["revision"]
                        or inputs["profile_revision"] != profile["revision"]):
                    raise _conflict("来源、预估或档案已变化，请重新核对。")
                if step == 1:
                    _compare(inputs, body["actual"])
                    row = {**row, "verified_hash": _hash(body["actual"])}
                elif step == 2:
                    stage = _stage(inputs, body["issued"])
                    # Check all dates. A later projection row can be hidden by
                    # this plan's cutoff, yet already carry the same invoice ID.
                    sales = self.pricing._input_rows(context, "output")["detail_rows"]
                    if any(str(r.get("发票号码", "")) == stage["invoice_number"] for r in sales):
                        raise _conflict("票号已在销项投影中，请先核对实票。")
                    if any(r.get("stage", {}).get("invoice_number") == stage["invoice_number"]
                           for r in state["records"].values()):
                        raise _conflict("票号已暂存，请查询原计划。")
                    row = {**row, "stage": stage, "stage_hash": _hash([digest, stage])}

            # All cooperating writers share the company root lock. Recheck both
            # state files inside it, then replace exactly one file per transition.
            with self.pricing._manual_write(context, root / DRAFT_FILE, snapshot["revision"]) as identity:
                if (active_state != _read_records(root, cid) or self.stock._state(context) != context["stock_state"]
                        or profile != read_profile(root, cid)):
                    raise _conflict("草稿或来源发生并发变化，请查询。")
                if step == 3:
                    quantities = {line["key"]: decimal_text(Decimal(line["quantity"])) for line in inputs["lines"]}
                    receipt = self.stock.confirm_draft(context, snapshot, view, digest, row["stage_hash"],
                                                       row["stage"]["invoice_number"], quantities)
                    return _result(digest, row, receipt, changed=True)
                updated = {**row, "draft_revision": step + 1, "requests": [*row["requests"], request_hash]}
                updated.pop("checksum", None)
                updated["checksum"] = _hash(updated)
                next_state = {**active_state, "revision": active_state["revision"] + 1,
                              "records": {**active_state["records"], digest: updated}}
                if state_size(next_state) > STATE_LIMIT_BYTES:
                    next_state = _trim_draft_state_for_limit(
                        root, cid, next_state, receipts, expected_identity=identity
                    )
                write_state(root, DRAFT_FILE, next_state, expected_identity=identity)
                if _read_records(root, cid) != next_state:
                    raise _conflict("草稿保存结果未知，请查询原计划。")
                return _result(digest, updated, changed=True)

    def storage(self, cid):
        """Bounded-file usage for the three company invoicing JSON files (warning only, no deletion)."""
        with PRICING_LOCK:
            root = self._root(cid)
            if directory_entry(Path(root))[0] != "present":
                raise ValueError("公司目录不可用，请核对原目录。")
            files = []
            for key, label, name in (
                ("profile", "开票核准档案", PROFILE_FILE),
                ("draft", "开票草稿暂存", DRAFT_FILE),
                ("stock_estimate", "成本开票预估", STOCK_INVOICING_FILE),
            ):
                path = Path(root) / name
                if _is_link_or_junction(path):
                    raise ValueError(f"{label}（{name}）为符号链接或联接，请人工核对原文件。")
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    used = 0
                except OSError as exc:
                    raise ValueError(f"{label}（{name}）不可读，请人工核对原文件。") from exc
                else:
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError(f"{label}（{name}）不是普通文件，请人工核对原文件。")
                    used = info.st_size
                files.append({
                    "key": key, "label": label, "name": name,
                    "used_bytes": used, "limit_bytes": STATE_LIMIT_BYTES,
                    "ratio": round(used / STATE_LIMIT_BYTES, 4),
                    "level": capacity_level(used),
                })
            levels = {"normal": 0, "warning": 1, "blocked": 2}
            return {
                "ok": True, "company_id": cid, "limit_bytes": STATE_LIMIT_BYTES,
                "warning_ratio": STATE_WARNING_RATIO,
                "max_level": max((item["level"] for item in files), key=lambda value: levels[value]),
                "files": files, "draft_volume_count": len(_volume_names(root)),
            }
