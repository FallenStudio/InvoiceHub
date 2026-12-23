"""Compare this company's draft versions and import one verified set of entries."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from zlib import error as ZlibError

from openpyxl.utils.exceptions import InvalidFileException

from invoice_hub.bank import jierui
from invoice_hub.bank.review_record import blocked, snapshot
from invoice_hub.services import company_voucher_review as review

PAGE = 8
EVENT_PAGE = 20
HISTORY = "历史"
# 旧版按秒命名，现行版追加微秒。同名表的只读核查须兼容两种归档。
BACKUP_SUFFIX = r"_[0-9]{8}_[0-9]{6}(?:_[0-9]{6})?\.xlsx"
BACKUP = re.compile("凭证草稿_.+" + BACKUP_SUFFIX)
READ_ERRORS = (OSError, ValueError, KeyError, BadZipFile, ParseError, InvalidFileException, TypeError, IndexError,
               EOFError, ArithmeticError, ZlibError, RuntimeError, SyntaxError)


class HistoryCache:
    """One immutable, short-lived timeline per workspace service. Never used for writes."""

    MAX_BYTES = 4 * 1024 * 1024
    LIFETIME = 120

    def __init__(self):
        self._lock = threading.Lock()
        self._entry = None

    def get(self, identity, page):
        with self._lock:
            if self._entry is None:
                return None
            token, expires, total, pages = self._entry
            if token != identity or time.monotonic() >= expires:
                self._entry = None
                return None
        # 各请求只反序列化自己的页，页面响应和可写的复核对象不共享引用。
        return total, json.loads(pages[page - 1]) if 1 <= page <= len(pages) else []

    def remember(self, identity, events):
        if len(events) <= EVENT_PAGE:
            return
        pages, used = [], 0
        for end in range(len(events), 0, -EVENT_PAGE):
            raw = json.dumps(events[max(0, end - EVENT_PAGE):end][::-1], separators=(",", ":")).encode("ascii")
            used += len(raw)
            if used > self.MAX_BYTES:
                return
            pages.append(raw)
        with self._lock:
            self._entry = (identity, time.monotonic() + self.LIFETIME, len(events), tuple(pages))


def linked(p):
    return p.is_symlink() or getattr(p, "is_junction", lambda: False)()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _folder(path, history):
    folder = path.parent / HISTORY if history else path.parent
    if linked(path.parent) or linked(folder) or (folder.exists() and not folder.is_dir()):
        raise ValueError("草稿或历史目录不可用，不能使用链接。")
    return folder


def backup(path, revision):
    # 生成与恢复共用同一备份规则。先独占创建并核对字节，绝不写入链接或覆盖旧备份。
    folder = _folder(path, True)
    folder.mkdir(exist_ok=True)
    destination = folder / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S_%f}.xlsx"
    if linked(path):
        raise ValueError("当前审核表不能使用链接。")
    # 先核对原件，分块复制到独占新文件，再从磁盘核验，避免同时持有整本 XLSX 的副本。
    if digest(path) != revision:
        raise ValueError("当前审核表已变化，请重新核对。")
    with path.open("rb") as source, destination.open("xb") as stream:
        try:
            shutil.copyfileobj(source, stream, length=1024 * 1024)
            stream.flush()
            if digest(destination) != revision:
                raise ValueError("备份校验失败，未替换当前审核表。")
        except (ValueError, OSError):
            stream.close()
            destination.unlink(missing_ok=True)
            raise
    return destination.name


def files(path, history):
    folder = _folder(path, history)
    if not folder.exists():
        return []
    choices = []
    for p in folder.glob("凭证草稿_*.xlsx"):
        if history and not BACKUP.fullmatch(p.name):
            continue
        if p != path and not linked(p) and p.is_file() and not p.samefile(path):
            choices.append(p)
    return sorted(choices, key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)


def related_backups(path):
    # 当前表可能已损坏，无法按来源验证。仅列同名表的系统时间戳备份，不允许跨表猜测业务。
    pattern = re.compile(re.escape(path.stem) + BACKUP_SUFFIX)
    return [p for p in files(path, True) if pattern.fullmatch(p.name) and p.stat().st_nlink == 1]


def backup_page(options, page):
    start = (page - 1) * PAGE
    items, warnings = [], []
    for p in options[start:start + PAGE]:
        try:
            if linked(p) or linked(p.parent):
                raise ValueError
            items.append({"file": p.name, "revision": digest(p),
                          "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")})
        except READ_ERRORS:
            warnings.append(f"{p.name} 无法读取，请检查文件。")
    return {"page": page, "total": len(options), "more": start + PAGE < len(options),
            "items": items, "warnings": warnings}


def inspect_rows(rows, page, keyword):
    # 仅显示备份内的历史事实，不按今天的科目、导出日志或发票重新匹配。
    query = keyword.strip().casefold()
    matches = [v for v in rows if not query or query in f"{v.month} 记-{v.number} {v.source}".casefold()]
    start = (page - 1) * PAGE
    items = []
    for v in matches[start:start + PAGE]:
        items.append({**snapshot(v), "number": v.number, "source": v.source, "approval": v.approval,
                      "event_count": v.event_count,
                      **{k: v.review.get(k, "") for k in ("flag", "reason", "correction", "result")}})
    return {"items": items, "page": page, "more": start + PAGE < len(matches), "total": len(matches)}


def _matches(target, other, live):
    # 未登记过复核的旧票仍可按票号和方向查看，不按同号、同额或银行行号推断同一业务。
    if target.proof and target.proof == other.proof:
        return True
    origin = live.origins.get(target.proof) if live else target.review.get("origin")
    if origin and origin == other.review.get("origin"):
        return True
    return target.source.startswith(("进项发票 ", "销项发票 ")) and target.source == other.source


def _restriction(target, other, live, exported):
    if exported or target.review.get("correction"):
        return "本张已导出，请走更正流程。"
    if blocked(other.review):
        return "所选版本有未解除的问题或更正记录。"
    if not live or not target.proof or other.proof != target.proof or target.month != other.month:
        return "原始资料或记入期不同，或缺少可核对的来源。"
    auto = review.generated(live, target)
    if not auto or live.errors(other) or target.source != other.source:
        return "所选分录与当前原始资料不符。"
    if other.review.get("baseline"):
        if other.review["baseline"] != review._baseline(auto):
            return "制单依据不同，请手工核对。"
    elif other.voucher_date.isoformat() != auto["date"]:
        return "无法核实制单日期。"
    if snapshot(other) == snapshot(target):
        return "日期和分录相同，无需恢复。"
    return ""


def _read(p, target, live, exported):
    if linked(p.parent) or linked(p):
        raise ValueError("不支持链接。")
    revision = digest(p)
    rows = [v for v in jierui.read_review_xlsx(p, event_slice=slice(-5, None)) if _matches(target, v, live)]
    if digest(p) != revision:
        raise ValueError("文件已变化。")
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError("同一业务有多张候选凭证。")
    other = rows[0]
    record = other.review
    events = record.get("events", [])
    return other, {
        "revision": revision, "file": p.name, "month": other.month, "number": other.number,
        "approval": other.approval, "flag": record.get("flag", ""), "reason": record.get("reason", ""),
        "correction": record.get("correction", ""), "result": record.get("result", ""),
        "count": other.event_count, "recent": [{k: e[k] for k in ("time", "action", "note")} for e in reversed(events[-5:])],
        "changes": review.differences(snapshot(other), snapshot(target)),
        "restriction": _restriction(target, other, live, exported),
        "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
    }


def compare(path, target, live, exported, history, page):
    options = files(path, history)
    start = (page - 1) * PAGE
    result = {"total": len(options), "page": page, "more": start + PAGE < len(options), "items": [], "warnings": []}
    for p in options[start:start + PAGE]:
        try:
            pair = _read(p, target, live, exported)
            if pair:
                result["items"].append(pair[1])
        except READ_ERRORS:
            result["warnings"].append(f"{p.name} 无法唯一核对，请检查文件及复核记录。")
    return result


def select(path, target, live, exported, selector):
    if (not isinstance(selector, dict) or type(selector.get("history")) is not bool
            or selector.get("confirm") is not True):
        raise ValueError("请先对照并确认要恢复的版本。")
    # 仅从重新列出的公司文件中选取，不能用客户端提供的名称拼路径。
    p = next((f for f in files(path, selector["history"]) if f.name == selector.get("file")), None)
    if p is None:
        raise ValueError("所选版本已移走或不可用，请重新对照。")
    pair = _read(p, target, live, exported)
    if not pair or pair[1]["revision"] != selector.get("revision"):
        raise ValueError("所选版本已变化，请重新对照。")
    if pair[1]["restriction"]:
        raise ValueError(pair[1]["restriction"])
    return p, pair[0]


def export_location(folder: Path, name):
    # 历史日志只用来定位本公司目录内的普通文件，不跟随旧路径、链接或工作簿中的地址。
    if not name or "/" in name or "\\" in name or ":" in name or not name.lower().endswith(".xlsx"):
        return False
    p = folder / name
    return not linked(p) and p.is_file()


def index_rows(groups, item, rows, revision):
    # 借用月份索引已读到的审核表，只保留用于比较的摘要，不在每张凭证上重复打开文件。
    item["version_revision"] = revision
    item["version_issues"] = {}
    for v in rows:
        # 月末核查只统计所选表，但不能隐藏其他现行表中尚未办结的更正。
        if v.review.get("correction") == "open":
            item.setdefault("open_corrections", {}).setdefault(v.month, []).append(v.number)
        keys = []
        if v.proof:
            keys.append(("proof", v.proof))
        if v.review.get("origin"):
            keys.append(("origin", v.review["origin"]))
        if v.source.startswith(("进项发票 ", "销项发票 ")):
            keys.append(("invoice", v.source))
        if not keys:
            continue
        state = {"分录": review._baseline(snapshot(v)), "来源": v.proof, "审核": v.approval,
                 "问题": tuple(v.review.get(k, "") for k in ("flag", "reason", "correction", "result"))}
        for key in keys:
            groups.setdefault(key, []).append((item, f"{v.month}#{v.number}", state))


def mark_differences(groups):
    for entries in groups.values():
        if len({item["name"] for item, _, _ in entries}) < 2:
            continue
        fields = [key for key in entries[0][2] if len({values[key] for _, _, values in entries}) > 1]
        if not fields:
            continue
        for item, key, _ in entries:
            issues = item["version_issues"].setdefault(key, [])
            issues.extend(field for field in fields if field not in issues)
