"""Read text-layer statements and labelled transfer slips from one immutable snapshot."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from bisect import bisect_right

# The source labels, never the account, dates or amounts, form a reusable layout.
META = {
    "own": ("本方账号", "银行账号", "账户号码", "账号", "账户号", "账户", "结算账号", "存款账号"),
    "period": ("对账期间", "账单期间", "交易期间", "起止日期", "查询期间", "查询日期范围", "交易起止日期", "账期", "对账周期", "账单周期", "查询区间"),
    "start": ("起始日期", "开始日期", "对账起始日"),
    "end": ("截止日期", "结束日期", "终止日期", "对账截止日"),
    "opening": ("期初余额", "月初余额", "上期余额", "上期结余", "上月余额"),
    "closing": ("期末余额", "月末余额", "本期结余", "本期余额"),
    "total_in": ("收入合计", "贷方合计", "贷方发生额合计", "本期贷方发生额", "收入总额", "收款合计"),
    "total_out": ("支出合计", "借方合计", "借方发生额合计", "本期借方发生额", "支出总额", "付款合计"),
    "count": ("交易笔数", "总笔数", "合计笔数", "发生笔数", "笔数"),
    "currency": ("币种", "货币"),
}
RECEIPT = {
    "date": ("交易日期", "转账日期", "交易时间", "记账日期", "入账日期", "日期", "记账日", "交易日"),
    "amount": ("金额", "金额(小写)", "小写金额", "转账金额", "交易金额", "人民币小写"),
    "payer": ("付款人", "付款人名称", "付款人户名", "付款方户名", "付款户名", "付款账户名称"),
    "payee": ("收款人", "收款人名称", "收款人户名", "收款方户名", "收款户名", "收款账户名称"),
    "payer_account": ("付款人账号", "付款方账号", "付款账号", "付款账户", "付款人账户"),
    "payee_account": ("收款人账号", "收款方账号", "收款账号", "收款账户", "收款人账户"),
    "flow_no": ("交易流水号", "流水号", "银行流水号", "业务流水号", "交易序号"),
    "receipt_no": ("回单编号", "回单号", "电子回单号"),
    "details": ("用途", "摘要", "附言", "备注"),
    "currency": META["currency"],
}
LABEL = re.compile(r"(?:^|\s+)([\u4e00-\u9fffA-Za-z()]{1,24})\s*:\s*")
PAGENO = re.compile(r"第\s*(\d+)\s*页?\s*[/,，]?\s*共\s*(\d+)\s*页")
TITLE = re.compile(r"[^:]{0,40}(?:电子回单|业务回单|转账回单|收款回单|付款回单|电子银行回单|电子回执|网银回单|电子银行业务回单)(?:\(.{1,12}\))?")


def clean(value) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def label(value) -> str:
    return re.sub(r"\s+", "", clean(value)).removesuffix("(元)")


def _lines(page):
    # Use glyph positions even when the PDF content stream draws by column.
    lines: list[list] = []
    words = sorted(page.get_text("words"), key=lambda w: (w[1], w[0]))
    if not words or len(words) > 60000:
        raise ValueError("PDF 没有可用文字层或页面过于复杂，请提供网银原始 PDF。")
    for word in words:
        if not lines or word[1] - lines[-1][0][1] > 3:
            lines.append([])
        lines[-1].append(word)
    return [sorted(line, key=lambda w: w[0]) for line in lines]


# Some text exports place labels and values in adjacent boxes without colons.
# Only known labels can delimit these fields. Free text is never a new key.
KNOWN = sorted({v for group in (META, RECEIPT) for names in group.values() for v in names}, key=len, reverse=True)
PLAIN = re.compile(r"(?<!\S)(" + "|".join(map(re.escape, KNOWN)) + r")\s+(?!\s*:)")
DATE_CELL = re.compile(r"\d{4}[-/年.]?\d{2}[-/月.]?\d{2}日?")


def _pairs(line: str) -> dict[str, str]:
    line = PLAIN.sub(r"\1:", line)
    hits = list(LABEL.finditer(line))
    result = {}
    for i, hit in enumerate(hits):
        key = label(hit[1])
        if key in result:
            raise ValueError("同一行出现重复标签，无法唯一定位。")
        result[key] = line[hit.end():hits[i+1].start() if i+1 < len(hits) else None].strip()
    return result


def _receipts(pages):
    rows, columns, numbers = [], [], []
    for page, lines in enumerate(pages, 1):
        sections: list[dict] = []
        for _, text in lines:
            if TITLE.fullmatch(label(text)):
                sections.append({})
            elif sections:
                pairs = _pairs(text)
                if pairs.keys() & sections[-1].keys():
                    raise ValueError(f"第 {page} 页回单标签重复，请核对回单分隔。")
                sections[-1].update(pairs)
        if not sections:
            raise ValueError("部分页面缺少电子回单标题。")
        for section in sections:
            if not columns:
                columns = list(section)
            if not 3 <= len(columns) <= 60 or section.keys() != set(columns):
                raise ValueError("回单缺少字段或混有不同版式，请按版式分别导出。")
            rows.append([section[c] for c in columns])
            numbers.append(page)
    return columns, rows, numbers, {}


def _statement_page(page, lines, aliases):
    tables = page.find_tables().tables
    if len(tables) > 1:
        raise ValueError("同页有多张表，无法唯一定位流水。")
    if tables:
        grid = tables[0]
        matrix = grid.extract()
        if not matrix:
            raise ValueError("未还原流水表格。")
        outside = [text for line, text in lines if not grid.bbox[1] <= (line[0][1]+line[0][3])/2 <= grid.bbox[3]]
        return [label(c) for c in matrix[0]], [[clean(c) for c in r] for r in matrix[1:]], outside
    # Borderless exports must have a single horizontal header and aligned cells.
    headers = [i for i, (line, _) in enumerate(lines)
               if len(line) >= 3 and sum(label(w[4]) in aliases for w in line) >= 2]
    if not headers:
        # Unknown terminology still permits explicit mapping: only the physical
        # header immediately before the first dated row is eligible.
        at = next((i for i, (line, _) in enumerate(lines) if len(line) >= 3 and
                   any(DATE_CELL.fullmatch(w[4]) for w in line)), 0)
        if at and len(lines[at-1][0]) >= 3 and all(re.fullmatch(r"[A-Za-z一-龥()]{1,24}", label(w[4])) for w in lines[at-1][0]):
            headers = [at-1]
    if len(headers) != 1:
        raise ValueError("无法定位唯一流水表头，请提供列对齐的文字 PDF 或 Excel。")
    at = headers[0]
    words = lines[at][0]
    columns = [label(w[4]) for w in words]
    edges = [(a[2]+b[0])/2 for a, b in zip(words, words[1:], strict=False)]
    rows = []
    outside = [t for _, t in lines[:at]]
    for line, text in lines[at+1:]:
        if PAGENO.fullmatch(text) or LABEL.match(text) or PLAIN.match(text):
            outside.append(text)
            continue
        cells = [""] * len(columns)
        for w in line:
            col = bisect_right(edges, (w[0]+w[2])/2)
            if DATE_CELL.fullmatch(cells[col]) and re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", w[4]):
                cells[col] += " " + w[4]
                continue
            if cells[col]:
                raise ValueError("同一列存在多个文本块，无法唯一还原流水。")
            cells[col] = clean(w[4])
        rows.append(cells)
    return columns, rows, outside


def extract(raw: bytes, aliases: set[str]):
    import fitz

    with fitz.open(stream=raw, filetype="pdf") as doc:
        if not 1 <= doc.page_count <= 100 or doc.needs_pass:
            raise ValueError("PDF 为空、加密或超过 100 页。")
        pages = []
        word_count = 0
        for page in doc:
            lines = [(line, " ".join(clean(w[4]) for w in line)) for line in _lines(page)]
            word_count += sum(len(line) for line, _ in lines)
            if word_count > 500000:
                raise ValueError("PDF 文字块过多，请分月导出。")
            pages.append(lines)
        # Identical headers from different banks must not inherit one another's
        # fixed accounts. Fingerprint only the page size and issuer in the heading.
        issuer = next((m[1] for _, text in pages[0][:8] if
                       (m := re.match(r"^([一-龥]{1,20}银行)(?:股份有限公司)?(?:$|.*(?:对账单|流水|明细|回单|回执))", label(text)))), "")
        rect = doc[0].rect
        signature = hashlib.sha256(f"{issuer}|{round(rect.width)}|{round(rect.height)}".encode()).hexdigest()
        if any(TITLE.fullmatch(label(t)) for _, t in pages[0]):
            return "receipt", *_receipts(pages), signature
        columns: list[str] = []
        rows, numbers, meta = [], [], {}
        for n, lines in enumerate(pages, 1):
            header, body, outside = _statement_page(doc[n-1], lines, aliases)
            if columns and header != columns:
                raise ValueError(f"第 {n} 页表头变化，不能合并。")
            columns = header
            if not any(any(r) for r in body) or len(rows)+len(body) > 20030:
                raise ValueError("存在空页或流水超过行数上限。")
            for text in outside:
                for match in PAGENO.finditer(text):
                    if (int(match[1]), int(match[2])) != (n, doc.page_count):
                        raise ValueError("PDF 页码与实际页数不符，请检查缺页或顺序。")
                for k, value in _pairs(PAGENO.sub("", text)).items():
                    if k in meta and meta[k] != value:
                        raise ValueError(f"第 {n} 页表外字段与前页不一致，请分开导出。")
                    meta[k] = value
            rows.extend(body)
            numbers.extend([n]*len(body))
        return "statement", columns, rows, numbers, dict(sorted(meta.items())), signature
