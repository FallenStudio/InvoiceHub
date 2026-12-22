"""Read-only inventory of company draft backups. No directory creation or recovery."""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from invoice_hub.services import company_voucher_publication as pub
from invoice_hub.services import company_voucher_versions as versions

PAGE = 8
MAX_ENTRIES = 10000
PARTS = {f"{side}_{name}": (side, i) for side in pub.SIDES for i, name in enumerate(pub.FILES, 1)}
WORKBOOK = re.compile(r"凭证草稿_([0-9]{4}-[0-9]{2})_([0-9]{4}-[0-9]{2})" + versions.BACKUP_SUFFIX)


def _info(path: Path, *, directory=False):
    info = path.lstat()
    if pub.linked(path) or not (stat.S_ISDIR(info.st_mode) if directory else
                                stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
        raise OSError("无法核实文件类型")
    return info


def _entries(folder, limit):
    try:
        _info(folder, directory=True)
    except FileNotFoundError:
        return
    with os.scandir(folder) as children:
        for index, child in enumerate(children):
            if index >= limit:
                raise OverflowError
            yield folder / child.name


def _time(timestamp):
    try:
        return datetime.fromtimestamp(timestamp).isoformat(sep=" ", timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return ""


@dataclass
class Entry:
    path: Path
    active: bool = False
    modified: int = 0
    size: int = 0
    workbook: str = ""
    problem: str = ""
    partial: bool = False
    manifest: dict | None = None

    def scan(self, scope):
        try:
            _info(self.path.parent, directory=True)
            self.modified = _info(self.path, directory=True).st_mtime_ns
            found = set()
            # 限定层级及文件名。即使最后的清单未写成，也统计已落盘的普通配套文件。
            for file in _entries(self.path, len(PARTS) + 2):
                if file.name not in PARTS and file.name != pub.MARKER:
                    self.partial = True
                    continue
                info = _info(file)
                self.size += info.st_size
                found.add(file.name)
                if info.st_size > (2048 if file.name == pub.MARKER else pub.LIMIT):
                    self.problem = "文件大小异常"
            if pub.MARKER not in found:
                self.problem = "缺少备份清单"
                return
            raw = pub._read(self.path / pub.MARKER)
            if not raw or pub._sha(raw) != self.path.name:
                self.problem = "备份清单不符"
                return
            data = pub._parse(raw)
            if data.get("scope") != scope:
                # 不返回其他公司、目录或未知来源清单中的业务期间。
                self.problem = "公司或目录不符"
                return
            self.workbook = data["name"]
            required = {name for name, (side, i) in PARTS.items() if data[side][i] is not None}
            if required - found:
                self.problem = "缺少配套文件"
            elif found - required - {pub.MARKER} or self.partial:
                self.problem = "含清单外文件"
            self.manifest = data
        except (ValueError, RecursionError):
            self.problem = "清单格式异常"
        except (OSError, OverflowError):
            self.problem = "无法安全读取"
            self.partial = True

    def view(self):
        # 全量只查目录和小清单。翻页才逐一核实该页的配套内容，不打开历史工作簿。
        if self.manifest and not self.problem:
            try:
                _info(self.path.parent, directory=True)
                _info(self.path, directory=True)
                _info(self.path / pub.MARKER)
                if pub._sha(pub._read(self.path / pub.MARKER) or b"") != self.path.name:
                    raise OSError("清单已变更")
                for name, (side, i) in PARTS.items():
                    expected = self.manifest[side][i]
                    path = self.path / name
                    if expected is None:
                        if pub._identity(path) is not None:
                            raise OSError("清单外文件")
                    else:
                        _info(path)
                        raw = pub._read(path)
                        if raw is None or pub._sha(raw) != expected:
                            self.problem = "配套内容与清单不符"
                            break
            except OSError:
                self.problem = "配套内容无法核实"
        return {"workbook": self.workbook, "modified": _time(self.modified / 1e9) if self.modified else "",
                "bytes": self.size, "active": self.active, "problem": self.problem}


def _active(folder, scope, warnings):
    try:
        _info(folder / pub.MARKER)
        raw = pub._read(folder / pub.MARKER)
        if raw:
            data = pub._parse(raw)
            if data.get("scope") == scope:
                return pub._sha(raw)
        warnings.append("当前核对记录没有可关联的本公司备份，请保留现场。")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError):
        warnings.append("无法核实当前核对记录，请保留全部备份。")
    return ""


def inventory(folder: Path, company_id: str, kind: str, page: int):
    warnings: list[str] = []
    batches: list[Entry] = []
    books: list[Entry] = []
    try:
        _info(folder.parent, directory=True)
        try:
            _info(folder, directory=True)
        except FileNotFoundError:
            pass
        scope = pub._scope(folder, company_id)
    except (OSError, RuntimeError):
        raise OSError("公司或草稿目录不可用") from None

    active = _active(folder, scope, warnings)
    partial = False
    for directory in (pub.ARCHIVE, versions.HISTORY):
        try:
            for path in _entries(folder / directory, MAX_ENTRIES):
                if directory == pub.ARCHIVE and re.fullmatch("[0-9a-f]{64}", path.name):
                    item = Entry(path, active=path.name == active)
                    item.scan(scope)
                    partial |= item.partial
                    batches.append(item)
                elif directory == versions.HISTORY and versions.BACKUP.fullmatch(path.name):
                    try:
                        info = _info(path)
                        # 兼容旧的自定义表名，只对可识别的期间提供同名查询，不把任意目录项传到页面。
                        match = WORKBOOK.fullmatch(path.name)
                        name = f"凭证草稿_{match[1]}_{match[2]}.xlsx" if match else ""
                        books.append(Entry(path, modified=info.st_mtime_ns, size=info.st_size, workbook=name))
                    except OSError:
                        partial = True
                        books.append(Entry(path, problem="无法安全读取"))
                elif path.name != ".DS_Store":
                    partial = True
        except OverflowError:
            partial = True
            warnings.append(f"“{directory}”超过 {MAX_ENTRIES} 项，仅统计已扫描部分。")
        except OSError:
            partial = True
            warnings.append(f"无法读取“{directory}”，请检查目录、连接和访问权限。")
    if active and not any(row.active for row in batches):
        # 当前中断优先于列表上限。只按公司核对记录定向补查，不把扫描截断误报为丢失。
        current = Entry(folder / pub.ARCHIVE / active, active=True)
        current.scan(scope)
        if current.modified:
            batches.append(current)
        else:
            warnings.append("未找到当前核对记录对应的配套备份，请保留现场并核对目录。")
    if partial:
        warnings.append("统计不完整。仅计入可识别的普通文件，已跳过链接、未知或无法读取的项目。")
    rows = batches if kind == "metadata" else books
    rows.sort(key=lambda row: (row.active, bool(row.problem), row.modified, row.path.name), reverse=True)
    pages = max(1, (len(rows) + PAGE - 1) // PAGE)
    page = min(page, pages)
    start = (page - 1) * PAGE
    # 结构异常是全量扫描的结果。只核验本页字节，不能据此推断其余批次都完好。
    issues = sum(bool(row.problem) for row in rows)
    items = [row.view() for row in rows[start:start + PAGE]]
    if _active(folder, scope, []) != active:
        raise OSError("核对记录已变化")
    return {"kind": kind, "page": page, "pages": pages, "more": page < pages, "partial": partial,
            "structure_issues": issues,
            "warnings": warnings, "active": bool(active),
            "metadata": {"count": len(batches), "bytes": sum(row.size for row in batches)},
            "workbooks": {"count": len(books), "bytes": sum(row.size for row in books)},
            "items": items}
