"""Deterministic table layouts. A header guess never authorizes an invalid balance chain."""
from __future__ import annotations

import calendar
import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import pdf_layout
from .models import (
    BankReceipt,
    BankStatement,
    Counterparty,
    StatementPage,
    StatementRow,
)

MAX_ROWS = 20000
MAX_BYTES = 20 * 1024 * 1024
FIELDS = {
    "date": ("交易日期", "记账日期", "记账日", "日期", "交易时间", "交易日", "入账日期", "入账时间", "账务日期", "记帐日期", "交易日期时间"),
    "balance": ("余额", "账户余额", "交易后余额", "本次余额", "账户结余", "交易余额", "账面余额", "帐户余额"),
    "inflow": ("收入", "收入金额", "贷方发生额", "贷方金额", "收款金额", "贷方", "存入", "存入金额", "贷方发生"),
    "outflow": ("支出", "支出金额", "借方发生额", "借方金额", "付款金额", "借方", "转出金额", "支取", "支取金额", "借方发生"),
    "amount": ("金额", "交易金额", "发生额"),
    "direction": ("借贷标志", "借贷方向", "方向", "收支标志", "收支方向", "借贷", "借贷标识"),
    "counterparty": ("对方户名", "对方名称", "收付款人名称", "对方账户名称", "交易对手名称", "对手户名", "对方单位名称"),
    "account": ("账号", "账户", "本方账号", "银行账号", "账户号码"),
    "details": ("摘要", "用途", "备注"),
    "flow_no": ("流水号", "交易流水号", "银行流水号", "业务流水号", "交易序号"),
}


def fingerprint(columns: list[str]) -> str:
    return hashlib.sha256(json.dumps(columns, ensure_ascii=False).encode()).hexdigest()


def _text(value) -> str:
    return value.isoformat() if isinstance(value, (date, datetime)) else str(value if value is not None else "").strip()


@dataclass
class Table:
    columns: list[str]
    rows: list[tuple[int, list[str]]]
    sha256: str
    footers: list[tuple[int, list[str]]] = field(default_factory=list)
    kind: str = "statement"
    pages: dict[int, int] = field(default_factory=dict)
    pdf_signature: str = ""

    @property
    def key(self):
        # Receipt labels must never select an identically named statement profile.
        prefix = ("receipt:" if self.kind == "receipt" else "")
        return prefix + fingerprint([self.pdf_signature, *self.columns] if self.pdf_signature else self.columns)

    @property
    def fields(self):
        if self.kind == "receipt":
            return pdf_layout.RECEIPT
        return {**FIELDS, **pdf_layout.META} if any(is_meta(c) for c in self.columns) else FIELDS


def is_meta(column: str) -> bool:
    return column.startswith("表外·")


def read_table(path: Path, raw: bytes | None = None) -> Table:
    try:
        return _read_table(path, raw)
    except (ValueError, OSError):
        raise
    except Exception as exc:
        # Parser-specific corrupt ZIP/PDF errors become a diagnostic at the API
        # boundary, with no source paths or library internals in the response.
        raise ValueError("文件结构无法读取，请核对 CSV / XLSX / 文字 PDF 原件。") from exc


def _read_table(path: Path, raw: bytes | None = None) -> Table:
    raw = path.read_bytes() if raw is None else raw
    if len(raw) > MAX_BYTES:
        raise ValueError("文件超过 20 MiB，请拆分后读取。")
    suffix = path.suffix.lower()
    signature = ""
    numbers: list[int] = []
    meta: dict[str, str] = {}
    if suffix == ".csv":
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030")
        matrix = list(csv.reader(io.StringIO(text)))
    elif suffix == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            if len(book.worksheets) != 1:
                raise ValueError("请提供只有一个工作表的对账单，避免选错账户。")
            matrix = []
            for row in book.active.iter_rows(values_only=True, max_col=min(book.active.max_column or 61, 61)):
                matrix.append([_text(value) for value in row])
                if len(matrix) > MAX_ROWS + 30:
                    raise ValueError("对账单行数超过上限。")
        finally:
            book.close()
    elif suffix == ".pdf":
        kind, header, body, numbers, meta, signature = pdf_layout.extract(raw, {n for names in FIELDS.values() for n in names})
        if kind == "receipt":
            if len(body) > MAX_ROWS:
                raise ValueError("回单超过行数上限。")
            return Table(header, list(enumerate(body, 1)), hashlib.sha256(raw).hexdigest(),
                         kind=kind, pages=dict(enumerate(numbers, 1)), pdf_signature=signature)
        matrix = [header, *body]
    else:
        raise ValueError("当前版式映射支持 CSV、单工作表 XLSX 和可还原表格的文字 PDF。")
    if not matrix or len(matrix) > MAX_ROWS + 30:
        raise ValueError("对账单为空或行数超过上限。")
    # A short title preamble is allowed. Never choose a table from the filename.
    header_index = next((i for i, row in enumerate(matrix[:30])
                         if any(_text(c) in FIELDS["balance"] for c in row)
                         and any(_text(c) in FIELDS["date"] for c in row)), None)
    if header_index is None:
        header_index = 0  # Unknown labels require explicit user mapping and full balance validation.
    columns = [_text(c) for c in matrix[header_index]]
    if any(is_meta(c) for c in columns) or len(columns) + len(meta) > 60 or not all(columns) or len(set(columns)) != len(columns):
        raise ValueError("表头空白、重复或列数过多，请先整理表头。")
    rows, footers, pages = [], [], {}
    for index, row in enumerate(matrix[header_index + 1:], header_index + 2):
        values = [_text(c) for c in row]
        if not any(values) or values == columns:
            continue
        if len(values) != len(columns):
            raise ValueError(f"第 {index} 行列数与表头不同。")
        if numbers:
            pages[index] = numbers[index - 2]
        target = footers if values[0] in {"合计", "总计", "本期合计"} else rows
        target.append((index, values + list(meta.values())))
    if len(rows) > MAX_ROWS:
        raise ValueError("流水超过两万笔。")
    if not rows or (len(rows) < 2 and not meta):
        raise ValueError("至少需要两行交易，才能独立验证借贷方向。")
    return Table(columns + [f"表外·{k}" for k in meta], rows, hashlib.sha256(raw).hexdigest(), footers, pages=pages, pdf_signature=signature)


def guess_mapping(columns: list[str], *, kind: str = "statement") -> dict[str, int]:
    result = {}
    aliases = pdf_layout.RECEIPT if kind == "receipt" else {**FIELDS, **pdf_layout.META}
    for field_name, names in aliases.items():
        hits = [i for i, name in enumerate(columns) if name.removeprefix("表外·") in names
                and (kind == "receipt" or is_meta(name) == (field_name in pdf_layout.META))]
        if len(hits) == 1:
            result[field_name] = hits[0]
    return result


def _amount(text: str, *, blank: bool = False) -> Decimal:
    if blank and text in {"", "-", "--"}:
        return Decimal("0.00")
    cleaned = re.sub(r"^(?:CNY|RMB|人民币|￥|¥)\s*", "", text).removesuffix("元").strip()
    if "," in cleaned and not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", cleaned):
        raise ValueError("金额千分位不合法。")
    cleaned = cleaned.replace(",", "")
    if not re.fullmatch(r"[+-]?\d{1,18}(?:\.\d{1,2})?", cleaned):
        raise ValueError("金额须为有限的到分数值。")
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError("金额无法读取。") from exc


def _day(text: str) -> date:
    match = re.fullmatch(r"(\d{4})[-/年.]?(\d{2})[-/月.]?(\d{2})日?(?:[ T]?(?:[01]\d|2[0-3]):?[0-5]\d(?::?[0-5]\d(?:\.\d+)?)?)?", text)
    if not match:
        raise ValueError("无法识别日期。")
    return date(*map(int, match.groups()))


def validate_mapping(table: Table, mapping: object) -> dict[str, int]:
    if not isinstance(mapping, dict) or any(key not in table.fields for key in mapping):
        raise ValueError("列映射包含未知字段。")
    if any(type(index) is not int or not 0 <= index < len(table.columns) for index in mapping.values()):
        raise ValueError("列映射超出表头范围。")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("一列不能同时映射多个字段。")
    if table.kind == "receipt":
        if not {"date", "amount", "payer_account", "payee_account"} <= mapping.keys():
            raise ValueError("回单须指定日期、金额及收付款双方账号。")
        known = guess_mapping(table.columns, kind="receipt")
        for field_name in ("payer_account", "payee_account", "flow_no", "currency", "receipt_no"):
            if field_name in known and mapping.get(field_name) != known[field_name]:
                raise ValueError("已识别的回单账号、流水号、回单编号或币种不能忽略或错配。")
        return dict(mapping)
    for key, index in mapping.items():
        if is_meta(table.columns[index]) != (key in pdf_layout.META):
            raise ValueError("表外字段与逐笔交易列不能互换。")
    # Omitting an inconvenient printed control must never turn a mismatch green.
    for index, column in enumerate(table.columns):
        if is_meta(column):
            for key, names in pdf_layout.META.items():
                if column[3:] in names and mapping.get(key) != index:
                    raise ValueError("已识别的表外核对字段缺失或重复，不能跳过。")
    if not {"date", "balance"} <= mapping.keys():
        raise ValueError("日期和余额是必需列。")
    if not ({"inflow", "outflow"} <= mapping.keys() or "amount" in mapping):
        raise ValueError("须指定收入与支出列，或单金额列。")
    if "amount" in mapping and ({"inflow", "outflow"} & mapping.keys()):
        raise ValueError("双金额列和单金额列不能混用。")
    return dict(mapping)


def account_fixed(value: object = "") -> str:
    if not isinstance(value, str) or (value.strip() and not re.fullmatch(r"[A-Za-z0-9-]{1,64}", value.strip())):
        raise ValueError("本方账号须为 1—64 位字母、数字或短横线，保留前导零。")
    return value.strip()


def _controls(table: Table, mapping: dict) -> dict:
    raw = {k: table.rows[0][1][i] for k, i in mapping.items() if k in pdf_layout.META}
    if raw.get("currency", "CNY").upper() not in {"CNY", "人民币", "RMB", "人民币元"}:
        raise ValueError("仅支持人民币流水。")
    if "own" in raw and not account_fixed(raw["own"]):
        raise ValueError("表外账号为空。")
    if "period" in raw:
        month = re.fullmatch(r"(\d{4})[-年/](\d{2})月?", raw["period"])
        if month:
            year, num = map(int, month.groups())
            end_day = calendar.monthrange(year, num)[1]
            raw["period"] = f"{year:04}-{num:02}-01至{year:04}-{num:02}-{end_day}"
        parts = re.fullmatch(r"(\d{4}[-/年.]?\d{2}[-/月.]?\d{2}日?)\s*(?:至|到|~|—|–|-+)\s*(\d{4}[-/年.]?\d{2}[-/月.]?\d{2}日?)", raw["period"])
        if not parts or "start" in raw or "end" in raw:
            raise ValueError("请核对账期，须有唯一的起止日期。")
        raw["start"], raw["end"] = parts.groups()
    result: dict = {"own": raw.get("own", "")}
    if "start" in raw or "end" in raw:
        first, last = _day(raw.get("start", "")), _day(raw.get("end", ""))
        if first > last or (last-first).days > 366:
            raise ValueError("账期起止日期错误或跨度超过一年。")
        result.update(start=first, end=last)
    if "count" in raw and (not re.fullmatch(r"\d{1,6}笔?", raw["count"]) or int(raw["count"].rstrip("笔")) != len(table.rows)):
        raise ValueError("原件交易笔数与提取笔数不符。")
    for key in ("opening", "closing", "total_in", "total_out"):
        if key in raw:
            result[key] = _amount(raw[key])
    return result


def _baseline(ordered, sign, controls, footer, mapping):
    first = ordered[0]["balance"] - sign * ordered[0]["delta"]
    last = ordered[-1]["balance"]
    income = sum((max(sign*r["delta"], Decimal(0)) for r in ordered), Decimal(0))
    expense = sum((max(-sign*r["delta"], Decimal(0)) for r in ordered), Decimal(0))
    start, end = controls.get("start"), controls.get("end")
    whole = bool(start and start.day == 1 and start.replace(day=calendar.monthrange(start.year, start.month)[1]) == end)
    missing = []
    if not whole:
        missing.append("完整自然月起止日期")
    for key, title in (("opening", "期初余额"), ("closing", "期末余额"), ("count", "交易笔数"),
                       ("total_in", "收入合计"), ("total_out", "支出合计")):
        if key not in mapping and not (key.startswith("total_") and footer["ok"]):
            missing.append(title)
    return {"verified": not missing, "missing": missing, "count": len(ordered),
            "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
            "opening": f"{first:.2f}", "closing": f"{last:.2f}", "inflow": f"{income:.2f}", "outflow": f"{expense:.2f}"}


def receipt_records(table: Table, mapping: object, *, source_file: str, accounts: set[str]) -> list[BankReceipt]:
    fields = validate_mapping(table, mapping)
    records = []
    seen = set()
    for line, cells in table.rows:
        values = {key: cells[i] for key, i in fields.items()}
        payer = account_fixed(values["payer_account"])
        payee = account_fixed(values["payee_account"])
        amount = _amount(values["amount"])
        day = _day(values["date"])
        if not payer or not payee or payer == payee or amount <= 0:
            raise ValueError(f"第 {line} 张回单双方账号或金额无效。")
        if values.get("currency", "CNY").upper() not in {"CNY", "人民币", "RMB", "人民币元"}:
            raise ValueError("仅支持人民币回单。")
        number = values.get("receipt_no", "")
        if number and number in seen:
            raise ValueError("回单编号重复。")
        seen.add(number)
        direction = "未知"
        if (payer in accounts) != (payee in accounts):
            direction = "收入" if payee in accounts else "支出"
        records.append(BankReceipt(
            receipt_id="", adapter="transfer-v1", source_file=source_file, source_sha256=table.sha256,
            page=table.pages[line], title="电子回单", txn_date=day, amount=amount, direction=direction,
            payer=Counterparty(values.get("payer", ""), payer), payee=Counterparty(values.get("payee", ""), payee),
            flow_no=values.get("flow_no", ""), receipt_no=number, purpose=values.get("details", ""),
            business_type="", business_no="", voucher_no="", remark="", fee_name="", verify_code="",
            customer_no="", taxpayer_id="", tax_ticket_no=""))
    return records


def evaluate(table: Table, mapping: object) -> dict:
    mapping = validate_mapping(table, mapping)
    parsed, breaks = [], []
    controls = _controls(table, mapping)
    for line, cells in table.rows:
        try:
            def get(key):
                return cells[mapping[key]] if key in mapping else ""  # noqa: B023 -- called within this iteration
            day, balance = _day(get("date")), _amount(get("balance"))
            if "amount" not in mapping:
                incoming, outgoing = _amount(get("inflow"), blank=True), _amount(get("outflow"), blank=True)
                if incoming < 0 or outgoing < 0 or (incoming and outgoing):
                    raise ValueError("收支须非负且不能同时非零。")
                delta = incoming - outgoing
            else:
                delta = _amount(get("amount"))
                if "direction" in mapping:
                    sign = {"收入": 1, "收": 1, "贷": 1, "贷方": 1, "C": 1,
                            "支出": -1, "付": -1, "借": -1, "借方": -1, "D": -1}.get(get("direction"))
                    if sign is None or delta < 0:
                        raise ValueError("方向标志未知，或有标志时金额为负。")
                    delta *= sign
            if "start" in controls and not controls["start"] <= day <= controls["end"]:
                raise ValueError("交易日期不在原件账期内。")
            if not delta:
                raise ValueError("交易金额为空或为零，无法判定收支。")
            if table.pages and "account" in mapping:
                account_fixed(get("account"))
            parsed.append({"line": line, "day": day, "balance": balance, "delta": delta,
                           "party": get("counterparty"), "account": get("account"),
                           "details": get("details"), "flow_no": get("flow_no")})
        except ValueError as exc:
            breaks.append({"row": line, "message": str(exc)})
    candidates = []
    candidates_with_errors = []
    net_in = sum((max(r["delta"], Decimal(0)) for r in parsed), Decimal(0))
    net_out = sum((max(-r["delta"], Decimal(0)) for r in parsed), Decimal(0))
    diagnostics = []
    # Ascending/descending and both bank viewpoints are independently tested. Only
    # one complete hypothesis may become a profile; column labels alone are guesses.
    for reverse in ((False, True) if len(parsed) > 1 else (False,)):
        ordered = list(reversed(parsed)) if reverse else parsed
        for sign in (1, -1):
            errors = []
            for previous, row in zip(ordered, ordered[1:], strict=False):
                if row["day"] < previous["day"] or previous["balance"] + sign * row["delta"] != row["balance"]:
                    errors.append({"row": row["line"], "message": "日期顺序或上一行余额 + 本行收支 ≠ 本行余额"})
            if not errors and ordered:
                # Printed controls are independent evidence. In particular, a missing
                # first transaction cannot be detected from adjacent balances alone.
                for key, value, title in (
                    ("opening", ordered[0]["balance"] - sign * ordered[0]["delta"], "期初余额"),
                    ("closing", ordered[-1]["balance"], "期末余额"),
                    ("total_in", net_in if sign == 1 else net_out, "收入合计"),
                    ("total_out", net_out if sign == 1 else net_in, "支出合计"),
                ):
                    if key in controls and value != controls[key]:
                        errors.append({"row": None, "message": f"原件{title} {controls[key]} 与流水推算 {value:.2f} 不符"})
                if errors:
                    candidates_with_errors.append(errors)
            if not errors and not breaks and (len(ordered) >= 2 or "opening" in controls):
                candidates.append({"reverse": reverse, "sign": sign})
            diagnostics.append(errors)
    best = min(candidates_with_errors or diagnostics, key=len) if diagnostics else []
    if len(candidates) != 1:
        breaks = breaks + best or [{"row": table.rows[0][0], "message": "方向不唯一，请补充跨日且有收支变化的交易。"}]
    footer = {"ok": None, "inflow": None, "outflow": None, "message": "未提供可核对页脚"}
    if table.footers:
        footer["ok"] = False
        try:
            if len(table.footers) != 1 or "amount" in mapping:
                raise ValueError("只支持单一整表收入/支出合计页脚；分页面小计或单金额合计须另行核对。")
            _, cells = table.footers[0]
            incoming = _amount(cells[mapping["inflow"]], blank=True)
            outgoing = _amount(cells[mapping["outflow"]], blank=True)
            # Footer columns use the selected source viewpoint; direction is applied only
            # when building the standard statement, so inverted bank labels remain checked.
            actual_in = sum((_amount(c[mapping["inflow"]], blank=True) for _, c in table.rows), Decimal(0))
            actual_out = sum((_amount(c[mapping["outflow"]], blank=True) for _, c in table.rows), Decimal(0))
            footer.update(inflow=f"{incoming:.2f}", outflow=f"{outgoing:.2f}")
            if (incoming, outgoing) != (actual_in, actual_out):
                raise ValueError("页脚收入/支出合计与交易行不符。")
            footer.update(ok=True, message="页脚合计成立")
        except ValueError as exc:
            footer["message"] = str(exc)
            breaks.append({"row": table.footers[0][0], "message": str(exc)})
    baseline = None
    if len(candidates) == 1 and not breaks:
        direction = candidates[0]
        baseline = _baseline(parsed[::-1] if direction["reverse"] else parsed, direction["sign"], controls, footer, mapping)
    return {"baseline": baseline, "controls": controls, "ok": len(candidates) == 1 and not breaks, "breaks": breaks[:100],
            "direction": candidates[0] if len(candidates) == 1 and not breaks else None,
            "rows": parsed, "footer": footer}


def statement(table: Table, mapping: dict, direction: dict, *, source_file: str, account_fixed: str = "") -> BankStatement:
    result = evaluate(table, mapping)
    if not result["ok"] or result["direction"] != direction:
        raise ValueError("新文件的余额链或方向与已确认版式不同。")
    controls = result["controls"]
    if controls["own"]:
        if account_fixed and account_fixed != controls["own"]:
            raise ValueError("手填账号与原件本方账号不一致。")
        account_fixed = controls["own"]
    rows = list(reversed(result["rows"])) if direction["reverse"] else result["rows"]
    accounts = {row["account"] for row in rows if row["account"]}
    # A fixed profile cannot hide a recognized account column that was left unmapped.
    # Check it too, so another account with the same headers is never silently merged.
    for i, label in enumerate(table.columns):
        if label in FIELDS["account"] and i != mapping.get("account"):
            if any(cells[i] != (account_fixed or row["account"]) for (_, cells), row in zip(table.rows, result["rows"], strict=True)):
                raise ValueError("文件账号与所选本方账号不一致，未套用。")
    if account_fixed and accounts and accounts != {account_fixed}:
        raise ValueError("文件账号与版式档案中手填的本方账号不一致，未套用。")
    if "account" in mapping and (len(accounts) != 1 or any(not row["account"] for row in rows)):
        raise ValueError("必须指定账号列，且一份对账单只含一个账号。")
    if not accounts and not account_fixed:
        raise ValueError("必须指定账号列或手填本方账号，且一份对账单只含一个账号。")
    identity = f"L{table.sha256[:16]}"
    built = []
    for seq, row in enumerate(rows, 1):
        delta = direction["sign"] * row["delta"]
        built.append(StatementRow(f"{identity}-{seq}", identity, table.pages.get(row["line"], 1), row["line"], row["day"], None, "", "", row["details"],
                                  max(delta, Decimal(0)), max(-delta, Decimal(0)), row["balance"], "", row["flow_no"], Counterparty(row["party"])))
    opening = built[0].balance - built[0].inflow + built[0].outflow
    footer = result["footer"]
    totals = (Decimal(footer["outflow"]), Decimal(footer["inflow"])) if footer["ok"] else (None, None)
    if direction["sign"] == -1:
        totals = tuple(reversed(totals))
    return BankStatement(identity, "confirmed-layout-v1", source_file, table.sha256, next(iter(accounts), account_fixed), "", "", "CNY",
                         controls.get("start", built[0].booking_date), controls.get("end", built[-1].booking_date), opening, built[-1].balance,
                         [StatementPage(0 if table.pages else 1, None, *totals, None)] if footer["ok"] else [], built, result["baseline"])
