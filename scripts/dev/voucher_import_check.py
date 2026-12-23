"""只读核对隔离副本中的单月工作区捷锐导出和序时账。无账套连接或状态写入。"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

from openpyxl import load_workbook

from invoice_hub.bank import jierui, review_record

JOURNAL = "日期\t凭证号\t摘要\t科目编码\t科目名称\t数量\t外币\t借方\t贷方"
LIMIT = 32 * 1024 * 1024


class Issue(ValueError):
    """Only fixed diagnostics and positions may be returned to the terminal."""


class Line(NamedTuple):
    day: str
    summary: str
    code: str
    debit: Decimal
    credit: Decimal
    quantity: Decimal | None
    unit: str
    supplier: str


def read_copy(path: Path) -> bytes:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > LIMIT:
        raise Issue("需要不超过 32 MiB 的普通文件副本")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise Issue("副本超限")
    return data


def amount(text, *, quantity=False):
    if not text:
        return None if quantity else Decimal(0)
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", text) or len(text) > 26:
        raise Issue("数值格式无效")
    value = Decimal(text.replace(",", ""))
    if not quantity and (value.as_tuple().exponent < -2 or value >= 10**18):
        raise Issue("金额超限或超过两位小数")
    return value


def line(month, day, summary, code, debit, credit, qty, unit, supplier):
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise Issue("日期格式无效") from exc
    if parsed.isoformat() != day or day[:7] != month:
        raise Issue("日期与核对期间不符")
    item = Line(day, summary, code, amount(debit), amount(credit), amount(qty, quantity=True), unit, supplier)
    if not summary.strip() or not code.strip() or bool(item.debit) == bool(item.credit):
        raise Issue("摘要、科目或借贷方向无效")
    return item


def number(text):
    if not re.fullmatch("[0-9]{1,9}", text) or not int(text):
        raise Issue("凭证号无效")
    return int(text)


def validate(groups):
    for no, rows in groups.items():
        if len({r.day for r in rows}) != 1 or sum(r.debit for r in rows) != sum(r.credit for r in rows):
            raise Issue(f"第 {no} 号日期不一致或借贷不平")


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Issue("导出记录存在重复键")
    return result


def history(data, name, month):
    # 工作区导出会跳过未通过或已导出的草稿。只按原文件名和实际导出号找分录。
    entries = json.loads(data, object_pairs_hook=unique_keys)["vouchers"]
    groups = {}
    for entry in entries.values():
        if entry["file"] != name:
            continue
        no = number(entry["number"])
        snap = entry["snapshot"]
        if (no in groups or entry["number"] != f"{no:03d}" or entry["month"] != month
                or not review_record.valid_snapshot(snap) or snap["month"] != month):
            raise Issue("导出记录重复、期间不符或无完整快照")
        groups[no] = [line(month, snap["date"], r["summary"], r["code"], r["debit"], r["credit"],
                           r["qty"], r["unit"], r["supplier"]) for r in snap["lines"]]
    if not groups:
        raise Issue("没有对应原文件的导出记录")
    validate(groups)
    return groups


def workbook(data, month):
    with ZipFile(BytesIO(data)) as archive:
        if sum(p.file_size for p in archive.infolist()) > 4 * LIMIT:
            raise Issue("工作簿解压后超限")
    book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.sheetnames) != 1:
            raise Issue("需要单表捷锐导出文件")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows()
        header = [c.value for c in next(rows)]
        if Counter(header) != Counter(jierui.DEFAULT_IMPORT_COLUMNS):
            raise Issue("需使用标准捷锐列，列名缺失、重复或不支持")
        groups = defaultdict(list)
        preparers = set()
        last = 0
        for pos, cells in enumerate(rows, 2):
            if len(cells) > len(header) or any(c.data_type in ("f", "e") for c in cells):
                raise Issue(f"导出第 {pos} 行含公式、错误或未知列")
            values = ["" if c.value is None else str(c.value) for c in cells]
            r = dict(zip(header, values + [""] * (len(header) - len(values)), strict=True))
            no = number(r["凭证号"])
            if r["凭证号"] != f"{no:03d}" or (last and no not in (last, last + 1)):
                raise Issue(f"导出第 {pos} 行凭证未连续分组")
            last = no
            preparers.add(r["制单人"])
            if r["凭证类别"] != "记" or not r["制单人"].strip() or len(preparers) != 1:
                raise Issue(f"导出第 {pos} 行类别或制单人异常")
            if r["附单据数"] != "0" or any(r[k] for k in ("项目", "客户", "部门", "员工", "存货", "单价",
                                                          "外币金额", "币种", "汇率", "审核人")):
                raise Issue(f"导出第 {pos} 行含未支持字段")
            groups[no].append(line(month, r["凭证日期"], r["摘要"], r["科目编码"], r["借方金额"],
                                   r["贷方金额"], r["数量"], r["计量单位"], r["供应商"]))
        validate(groups)
        return dict(groups)
    finally:
        book.close()


def journal(data, month, count):
    rows = data.decode("utf-8-sig").splitlines()
    # 普通九列序时账没有供应商。第十列只接受明确标注的独立辅助读回，不能从摘要猜。
    auxiliary = bool(rows and rows[0] == JOURNAL + "\t供应商")
    if auxiliary or (rows and rows[0] == JOURNAL):
        rows = rows[1:]
    groups = defaultdict(list)
    labels = {}
    for pos, raw in enumerate(rows, 1):
        cells = raw.split("\t")
        if len(cells) != 9 + auxiliary or not cells[1].startswith("记-") or cells[6]:
            raise Issue(f"序时账数据第 {pos} 行列数、凭证类别或外币不支持")
        day, label, summary, code, _, quantity, _, debit, credit = cells[:9]
        qty, _, unit = quantity.strip().partition(" ")
        no = number(label[2:])
        if labels.setdefault(no, label) != label:
            raise Issue(f"序时账数据第 {pos} 行同号写法不一致")
        groups[no].append(line(month, day, summary, code, debit, credit, qty, unit.strip(),
                               cells[9] if auxiliary else ""))
    if len(groups) != count:
        raise Issue("序时账张数与独立计数不符")
    validate(groups)
    return dict(groups), auxiliary


SUPPLIER_HEADER = "日期\t科目编码\t凭证号\t摘要\t借方\t贷方\t供应商"


def attach_suppliers(data, month, groups, expected):
    # 供应商来自独立辅助账查询条件。只匹配本批的唯一分录，不用导出户名消除歧义。
    rows = data.decode("utf-8-sig").splitlines()
    if not rows or rows[0] != SUPPLIER_HEADER or len(rows) == 1:
        raise Issue("请提供带表头的本批供应商明细")
    index = defaultdict(list)
    for no in expected:
        for pos, item in enumerate(groups.get(no, ())):
            index[(no, *item[:5])].append(pos)
    for n, raw in enumerate(rows[1:], 1):
        cells = raw.split("\t")
        if len(cells) != 7 or not cells[2].startswith("记-") or not cells[6].strip():
            raise Issue(f"供应商明细第 {n} 行格式或户名无效")
        day, code, label, summary, debit, credit, supplier = cells
        no = number(label[2:])
        detail = line(month, day, summary, code, debit, credit, "", "", supplier)
        matches = index.pop((no, *detail[:5]), [])
        if len(matches) != 1:
            raise Issue(f"供应商明细第 {n} 行重复或无法唯一对应本批分录")
        pos = matches[0]
        groups[no][pos] = groups[no][pos]._replace(supplier=supplier)


def signature(rows):
    # 仅提示疑似重复。不同业务可能同日同额，不据此合并，也不把改号视为新业务。
    return frozenset(Counter((r.day, r.code, r.debit, r.credit) for r in rows).items())


def compare(month, export, before, before_count, before_max, after=None, after_count=None, suppliers=None):
    if suppliers is not None and after is None:
        raise Issue("供应商明细须与导入后序时账一起核对")
    if (after is None) != (after_count is None):
        raise Issue("导入后序时账和张数需同时提供")
    path = export.with_name(jierui.EXPORTED_FILE)
    expected = history(read_copy(path), export.name, month)
    actual = workbook(read_copy(export), month)
    if expected != actual:
        wrong = min(no for no in expected.keys() | actual.keys() if expected.get(no) != actual.get(no))
        raise Issue(f"第 {wrong} 号导出文件与原始导出记录不一致")
    base, base_aux = journal(read_copy(before), month, before_count)
    if max(base, default=0) != before_max:
        raise Issue("导入前最大号与基线不符")
    if sorted(expected) != list(range(before_max + 1, before_max + len(expected) + 1)):
        raise Issue("未接续导入前最大号，可能重复或断号")
    problems = []
    known = {signature(rows) for rows in base.values()}
    for no, rows in expected.items():
        if signature(rows) in known:
            problems.append(f"第 {no} 号与原账分录相似，需排除重复")
    result = {"month": month, "before": before_count, "expected": len(expected),
              "first": min(expected), "last": max(expected),
              "lines": sum(map(len, expected.values())),
              "total": f"{sum(r.debit for rows in expected.values() for r in rows):.2f}",
              "scope": "仅离线文件核对，未连接账套", "issues": problems}
    result["supplier_lines"] = sum(bool(r.supplier) for rows in expected.values() for r in rows)
    if after is None:
        return dict(result, status="review" if problems else "precheck_only")
    observed, has_aux = journal(read_copy(after), month, after_count)
    result["after"] = after_count
    if after_count != before_count + len(expected):
        problems.append("前后张数增量不符")
    if base and base_aux != has_aux:
        problems.append("前后序时账辅助列口径不同")
    for no, rows in base.items():
        if Counter(observed.get(no, ())) != Counter(rows):
            problems.append(f"原第 {no} 号缺失或变化")
    if suppliers is not None:
        if has_aux:
            raise Issue("已有供应商列，不得用另一份明细覆盖")
        attach_suppliers(read_copy(suppliers), month, observed, expected)
    for no in sorted(observed.keys() - base.keys() - expected.keys()):
        problems.append(f"多出第 {no} 号，核对改号或重复导入")
    for no, rows in expected.items():
        if no not in observed:
            problems.append(f"缺少第 {no} 号")
        # 同一凭证内允许读回换序，但保留完全相同行的次数和供应商与分录的对应关系。
        elif Counter(r[:-1] for r in observed[no]) != Counter(r[:-1] for r in rows):
            problems.append(f"第 {no} 号日期、摘要、科目、数量单位或借贷分录不符")
        elif not has_aux and suppliers is None and any(r.supplier for r in rows):
            problems.append(f"第 {no} 号缺少供应商读回证据")
        elif Counter(observed[no]) != Counter(rows):
            problems.append(f"第 {no} 号供应商不符")
    return dict(result, status="review" if problems else "files_match")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, help="YYYY-MM")
    parser.add_argument("--export", type=Path, required=True, help="与已导出凭证.json 同目录的原名 XLSX 副本")
    parser.add_argument("--before", type=Path, required=True, help="导入前整月序时账，零张需显式提供空文件")
    parser.add_argument("--before-count", type=int, required=True, help="独立核对的原凭证张数")
    parser.add_argument("--before-max", type=int, required=True, help="原最大号，零张填 0")
    parser.add_argument("--after", type=Path, help="导入后整月序时账")
    parser.add_argument("--after-count", type=int, help="独立核对的导入后凭证总张数")
    parser.add_argument("--suppliers", type=Path, help="本批独立供应商明细，仅与九列导入后序时账同用")
    args = parser.parse_args(argv)
    try:
        result = compare(**vars(args))
    except Issue as exc:
        result = {"status": "invalid", "issues": [str(exc)]}
    except Exception:
        # 底层解析异常可能含路径、单元格原文或业务标识，终端只报告固定诊断。
        result = {"status": "invalid", "issues": ["请核对副本、日期、文件格式和导出记录结构"]}
    print(json.dumps(result, ensure_ascii=False))
    return {"files_match": 0, "precheck_only": 0, "review": 1, "invalid": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
