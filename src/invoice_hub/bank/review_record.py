"""Review metadata travels with the first row of the voucher in the private workbook."""
from __future__ import annotations

import json
import zlib

PREFIX = "复核记录_v1_"
SIZE = 24000
MAX_PARTS = 256
FIELDS = {"summary": "摘要", "code": "科目", "debit": "借方", "credit": "贷方", "supplier": "供应商",
          "qty": "数量", "unit": "单位", "slot": "槽位"}


class PendingEvents:
    """Only used while editing. The original, fully validated entries are append-only."""

    def __init__(self, events):
        # 只压缩进程内已核验的事件，不对外部表格直接解压。写表仍逐张还原为 v1 JSON。
        self._original = zlib.compress(json.dumps(events, separators=(",", ":")).encode("ascii"), level=1)
        self._added = []

    def append(self, event):
        self._added.append(event)

    def complete(self):
        return json.loads(zlib.decompress(self._original)) + self._added


def snapshot(voucher):
    return {"date": voucher.voucher_date.isoformat(), "month": voucher.month,
            "lines": [{key: (format(line[key].normalize(), "f") if key == "qty" else str(line[key]))
                       if line[key] is not None else "" for key in FIELDS}
                      for line in voucher.lines]}


def valid_snapshot(data):
    return (isinstance(data, dict) and isinstance(data.get("date"), str) and isinstance(data.get("month"), str)
            and isinstance(data.get("lines"), list) and bool(data["lines"])
            and all(isinstance(line, dict) and all(isinstance(line.get(k), str) for k in FIELDS)
                    for line in data["lines"]))


def _event(event):
    return (isinstance(event, dict) and all(isinstance(event.get(k), str) for k in ("time", "action", "note"))
            and isinstance(event.get("changes"), list)
            and all(isinstance(d, dict) and all(isinstance(d.get(k), str) for k in ("field", "before", "after"))
                    for d in event["changes"]))


def _account_edits(edits):
    return isinstance(edits, dict) and len(edits) <= 500 and all(
        index.isdecimal() and isinstance(item, dict) and isinstance(item.get("code"), str)
        and isinstance(item.get("note"), str) and len(item["note"]) <= 500
        for index, item in edits.items())


def read(parts, voucher):
    # 短记录右侧的空列合法，内部缺段不能跳过，否则 JSON 仍可能合法但备注已经丢字。
    end = len(parts)
    while end and parts[end - 1] in (None, ""):
        end -= 1
    if not end:
        return {}
    try:
        if end > MAX_PARTS or any(not isinstance(p, str) or not p.startswith("IH:")
                                  or not 3 < len(p) <= SIZE + 3 for p in parts[:end]):
            raise ValueError
        data = json.loads("".join(p[3:] for p in parts[:end]))
        if (not isinstance(data, dict) or data.get("proof") != voucher.proof
                or data.get("source") != voucher.source or not isinstance(data.get("events"), list)
                or not all(_event(e) for e in data["events"])
                or not _account_edits(data.get("account_edits", {}))
                or ("undo" in data and not valid_snapshot(data["undo"]))
                or ("export" in data and (not isinstance(data["export"], dict) or not all(
                    isinstance(data["export"].get(k), str) for k in ("file", "number", "exported_at", "month"))))
                or not all(isinstance(data.get(k, ""), str) for k in ("flag", "reason", "result", "origin", "baseline"))
                or data.get("correction") not in (None, "open", "closed")):
            raise ValueError
        return data
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"{voucher.month} 记-{voucher.number} 复核记录损坏或错位，请检查原表或历史备份。") from exc


def write(sheet, vouchers):
    from openpyxl.utils import get_column_letter

    columns = [c.column for c in sheet[1] if str(c.value).strip().startswith(PREFIX)]
    last_column = sheet.max_column
    for voucher in vouchers:
        if getattr(voucher, "event_count", None) is not None:
            raise ValueError("不能用只读历史摘要覆盖完整复核记录。")
        if not voucher.review:
            continue
        data = dict(voucher.review, proof=voucher.proof, source=voucher.source)
        if isinstance(data.get("events"), PendingEvents):
            data["events"] = data["events"].complete()
        # Excel 会静默截断长文本。按 ASCII 分段并加固定前缀，备注永远不会作为公式执行。
        raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
        # 共享字符串读取器会移除 x005F_ 转义。把它写成等价 JSON，避免另存后备注被改字。
        raw = raw.replace("x005F_", r"\u0078005F_")
        chunks = ["IH:" + raw[i:i + SIZE] for i in range(0, len(raw), SIZE)]
        if len(chunks) > MAX_PARTS:
            raise ValueError("复核历史超出审核表容量，未覆盖原表。")
        while len(columns) < len(chunks):
            last_column += 1
            col = last_column
            sheet.cell(1, col, PREFIX + str(len(columns) + 1))
            sheet.column_dimensions[get_column_letter(col)].hidden = True
            columns.append(col)
        for i, col in enumerate(columns):
            sheet.cell(voucher.first_row, col).value = chunks[i] if i < len(chunks) else None


def blocked(review):
    if review.get("correction"):
        return "已进入导出更正记录，原凭证不能再次导出。"
    if review.get("flag"):
        return "人工标记尚未处理，请先核对并解除标记。"
    return ""
