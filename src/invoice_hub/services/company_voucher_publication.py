"""Check a draft and its shared metadata after an interrupted publication."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from pathlib import Path

from invoice_hub.bank.jierui import _atomic
from invoice_hub.bank.stock_mapping import unique_object
from invoice_hub.bank.vouchers import PERIOD_OVERRIDES_FILE
from invoice_hub.services.company_voucher_versions import digest, linked

GENERATION_FILE = "草稿生成参数.json"
MARKER = ".凭证发布核对.json"
FILES = (GENERATION_FILE, PERIOD_OVERRIDES_FILE)
ARCHIVE = "配套备份"
LIMIT = 8 * 1024 * 1024
SIDES = ("before", "after")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _scope(folder, company_id):
    return _sha(json.dumps([company_id, str(folder.resolve())]).encode())


def _batch(folder, batch):
    directory = folder / ARCHIVE
    if not re.fullmatch("[0-9a-f]{64}", batch) or any(linked(p) for p in (folder.parent, folder, directory, directory / batch)):
        raise OSError("备份目录异常")
    return directory / batch


def _create(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if _read(path) != raw:
        raise OSError("备份校验失败")


def _read(path: Path, *, workbook=False):
    # 只有确实不存在才算空。断连、拒绝访问及链接不能按“从未生成”处理。
    if linked(path.parent) or linked(path):
        raise OSError("草稿或配套文件不能使用链接")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    limit = 2048 if path.name == MARKER else LIMIT
    if not stat.S_ISREG(info.st_mode) or (not workbook and info.st_size > limit):
        raise OSError("文件类型或核对记录大小异常")
    if workbook:
        return digest(path)
    with path.open("rb") as stream:
        raw = stream.read(info.st_size + 1)
    if len(raw) != info.st_size:
        raise OSError("读取期间文件大小已变化")
    return raw


def replace_metadata(path, raw, *, guard=None):
    def write(tmp):
        with tmp.open("wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())

        if guard:
            guard()

    _atomic(path, write)


def snapshot(folder):
    return {name: _read(folder / name) for name in FILES}


def _state(revision, values):
    return [revision, *(hashlib.sha256(values[n]).hexdigest() if values[n] is not None else None for n in FILES)]


def _clear(marker, raw):
    if _read(marker) != raw:
        raise OSError("核对记录已变化")
    marker.unlink()


class MixedVersions(ValueError):
    """Only include server-validated filenames and fixed status labels in UI diagnostics."""


def _parse(raw):
    data = json.loads(raw, object_pairs_hook=unique_object)
    if (not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] not in (1, 2)
            or not isinstance(data.get("name"), str)
            or not re.fullmatch(r"凭证草稿_[0-9]{4}-[0-9]{2}_[0-9]{4}-[0-9]{2}\.xlsx", data["name"])):
        raise ValueError("核对记录异常")
    for key in ("before", "after"):
        values = data.get(key)
        if (not isinstance(values, list) or len(values) != 3 or any(
                value is not None and (not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value))
                for value in values)):
            raise ValueError("核对记录不完整")
    if data["version"] == 2:
        for key, length in (("scope", 64), ("nonce", 32)):
            if not isinstance(data.get(key), str) or not re.fullmatch("[0-9a-f]{%d}" % length, data[key]):
                raise ValueError("备份标识异常")
        if not data["after"][0]:
            raise ValueError("缺少候选表版本")
    return data


def check(folder: Path, *, clear=False):
    """GET is strictly read-only. Only a later explicit write can retire a resolved marker."""
    marker = folder / MARKER
    raw = _read(marker)
    if raw is None:
        return
    data = _parse(raw)
    # 参数和记入期由全公司共用。只打开另一份可读工作簿不能证明这次写入完整。
    current = _state(_read(folder / data["name"], workbook=True), snapshot(folder))
    if current not in (data["before"], data["after"]):
        labels = []
        for name, actual, old, new in zip((data["name"], *FILES), current, data["before"], data["after"], strict=True):
            if actual == old == new:
                continue
            state = "写入前" if actual == old else "写入后" if actual == new else "缺失" if actual is None else "其他版本"
            labels.append(f"{name}（{state}）")
        raise MixedVersions("、".join(labels))
    if clear:
        _clear(marker, raw)


class Publication:
    def __init__(self, path, previous, expected, before, after, *, company_id=""):
        self.path = path
        self.marker = path.parent / MARKER
        self.before = before
        self.after = after
        self.expected = expected
        self.record = json.dumps({"version": 2, "name": path.name, "scope": _scope(path.parent, company_id),
                                  "nonce": uuid.uuid4().hex, "before": _state(previous, before),
                                  "after": _state(expected, after)}, ensure_ascii=False).encode("utf-8")

    def begin(self):
        # 先独占备份并核验前后原字节，最后写清单。核对记录只含摘要，不能从客户端指定恢复文件。
        directory = _batch(self.path.parent, _sha(self.record))
        directory.mkdir(parents=True, exist_ok=False)
        for side, values in zip(SIDES, (self.before, self.after), strict=True):
            for name, raw in values.items():
                if raw is not None:
                    _create(directory / f"{side}_{name}", raw)
        _create(directory / MARKER, self.record)
        with self.marker.open("xb") as stream:
            identity = os.fstat(stream.fileno())
            try:
                stream.write(self.record)
                stream.flush()
                os.fsync(stream.fileno())
            except OSError:
                # 尚未写任何业务文件。写满时只能移除本次独占创建的残缺记录。
                try:
                    stream.close()
                finally:
                    if os.path.samestat(identity, self.marker.lstat()):
                        self.marker.unlink()
                raise
        if _read(self.marker) != self.record:
            raise OSError("核对记录写入失败")

    def verify(self):
        if snapshot(self.path.parent) != self.after or _read(self.marker) != self.record:
            raise OSError("发布期间配套文件已变更")

    def finish(self):
        self.verify()
        if _read(self.path, workbook=True) != self.expected:
            raise OSError("审核表写入结果无法核实")
        _clear(self.marker, self.record)

    def rollback(self):
        # 只撤回本次写入的字节。如果外部已另存，保留现场与核对记录，不覆盖第三个版本。
        if _read(self.marker) != self.record:
            raise OSError("核对记录已变更")
        for name in FILES:
            path = self.path.parent / name
            old = self.before[name]
            now = _read(path)
            if now == old:
                continue
            if now != self.after[name]:
                raise OSError("配套文件另有变更")
            if old is None:
                path.unlink()
            else:
                replace_metadata(path, old)
        if snapshot(self.path.parent) != self.before:
            raise OSError("配套文件未恢复")
        _clear(self.marker, self.record)


def _describe(name, raw, workbook):
    if raw is None:
        return "无文件"
    data = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(data, dict):
        raise ValueError("配套格式错误")
    if name == GENERATION_FILE:
        params = data.get(workbook)
        if params is None:
            return f"共 {len(data)} 份参数，本表未登记"
        if not isinstance(params, dict) or not isinstance(params.get("booked", []), list):
            raise ValueError("生成参数错误")
        date_mode = "月末记账" if params.get("month_end", True) else "按业务日期记账"
        ledger = "指定科目表" if params.get("ledger") else "默认科目表"
        return f"{date_mode} · {ledger} · {len(params.get('booked', []))} 份序时账"
    if type(data.get("revision")) is not int or not isinstance(data.get("invoices"), dict):
        raise ValueError("记入期格式错误")
    return f"第 {data['revision']} 版 · {len(data['invoices'])} 张发票调整"


def _difference(name, now, target, workbook):
    action = "保留" if now == target else "撤下" if target is None else "补回" if now is None else "替换"
    row = {"name": name, "action": action,
           "current": _describe(name, now, workbook), "target": _describe(name, target, workbook)}
    if name == PERIOD_OVERRIDES_FILE and now != target:
        # 改记入期只涉及一张票。返回月份与尾号，避免在恢复对话框暴露整份公司的票号和说明。
        current, desired = (json.loads(raw)["invoices"] if raw else {} for raw in (now, target))
        changed = [key for key in current.keys() | desired.keys() if current.get(key) != desired.get(key)]
        if len(changed) == 1:
            key = changed[0]
            for label, invoices in (("current", current), ("target", desired)):
                month = "无人工调整"
                if key in invoices:
                    entry = invoices[key]
                    if not isinstance(entry, dict) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", str(entry.get("month"))):
                        raise ValueError("记入期错误")
                    month = entry["month"]
                suffix = f"尾号 {key[-4:]}" if key.isascii() and key.isdigit() and len(key) > 4 else "该发票"
                row[label] += f" · {suffix} {month}"
    return row


def _identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def _read_archive(folder, raw, data, company_id):
    if data["scope"] != _scope(folder, company_id):
        raise ValueError("公司或目录已变化")
    directory = _batch(folder, _sha(raw))
    if _read(directory / MARKER) != raw:
        raise ValueError("备份清单不匹配")
    versions = {}
    for side in SIDES:
        values = {name: _read(directory / f"{side}_{name}") for name in FILES}
        if _state(data[side][0], values) != data[side]:
            raise ValueError("备份不完整")
        versions[side] = values
    return versions


class Recovery:
    """Read only the active publication. A completed batch can be queried, never re-applied."""

    def __init__(self, folder, company_id, batch=""):
        self.folder = folder
        self.marker = folder / MARKER
        self.company_id = company_id
        self.raw = _read(self.marker)
        self.view: dict[str, object] = {"status": "blocked", "message": "无法确认文件版本，请人工核对。"}
        record = self.raw
        if batch:
            # 回执丢失时只查原批次。即使核对记录已退出，也需用备份清单和三个现行文件证明结果。
            record = _read(_batch(folder, batch) / MARKER)
            if not record or _sha(record) != batch or self.raw not in (None, record):
                self.view["message"] = "原批次已变化或无法查询，请重新核查当前文件。"
                return
        if record is None:
            self.view.update(status="none", message="未发现中断记录，请检查审核表和历史备份。")
            return
        data = self.data = _parse(record)
        self.workbook = folder / data["name"]
        self.view.update(name=data["name"], batch=_sha(record))
        self.paths = (self.marker, self.workbook, *(folder / name for name in FILES))
        self.identities = [_identity(path) for path in self.paths]
        self.current = snapshot(folder)
        revision = _read(self.workbook, workbook=True)
        state = _state(revision, self.current)
        matches = [side for side in SIDES if data[side][0] == revision]
        if data["version"] == 1:
            self.view["message"] = "旧版核对记录没有配套备份，请人工核对，不能直接恢复。"
            return
        if data["scope"] != _scope(folder, company_id):
            self.view["message"] = "公司或草稿目录与备份不符，已停止恢复。"
            return
        if state in (data["before"], data["after"]):
            self.view.update(status="consistent", absent=revision is None, message="审核表与配套文件已一致。")
            return
        if self.raw is None or len(matches) != 1:
            self.view["message"] = "无法根据当前审核表唯一确定版本，请核查外部另存或缺失的文件。"
            return
        for index, name in enumerate(FILES, 1):
            if state[index] not in (data["before"][index], data["after"][index]):
                self.view["message"] = f"{name} 缺失或另有修改，已保留现场，不能覆盖。"
                return
        side = matches[0]
        try:
            self.versions = _read_archive(folder, record, data, company_id)
            self.target = self.versions[side]
            rows = [_difference(name, self.current[name], self.target[name], data["name"]) for name in FILES]
        except (ValueError, RecursionError, OSError):
            self.view["message"] = "配套备份缺失、损坏或无法核实，请保留现场并人工核对。"
            return
        if self.identities != [_identity(path) for path in self.paths]:
            raise OSError("预览期间文件已变化")
        token = _sha(record + json.dumps([state, self.identities]).encode())
        self.view.update(status="ready", side=side, absent=revision is None, plan_hash=token, files=rows,
                         message="审核表尚未生成" if revision is None else "审核表为写入前版本" if side == "before" else "审核表为写入后版本")

    def _guard(self):
        # 每个临时文件落盘后再查原件和备份。再次中断保留原核对记录，下一次按剩余差异重新预览。
        if (_read_archive(self.folder, self.raw, self.data, self.company_id) != self.versions
                or _read(self.workbook, workbook=True) != self.data[self.view["side"]][0]
                or _read(self.marker) != self.raw or snapshot(self.folder) != self.current
                or self.identities != [_identity(path) for path in self.paths]):
            raise OSError("恢复期间文件已变化")

    def apply(self):
        if self.view["status"] != "ready":
            raise ValueError("没有可恢复的配套文件")
        for index, name in enumerate(FILES, 2):
            path, target = self.paths[index], self.target[name]
            if self.current[name] == target:
                continue
            if target is None:
                # 原本不存在时，当前精确字节已在同批次备份中。仅撤下本批新增的固定配套文件。
                self._guard()
                path.unlink()
            else:
                replace_metadata(path, target, guard=self._guard)
            self.identities[index] = _identity(path)
            self.current[name] = target
        self._guard()
        _clear(self.marker, self.raw)
