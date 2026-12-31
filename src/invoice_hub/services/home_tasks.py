"""本机首页待办。周期、关联日与完成日分别用于清单、日历标记和完成记录。"""

from __future__ import annotations

import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast

from invoice_hub.domain.models import utc_now_text

SCOPES = ("day", "week", "month", "year")
BUCKET = {"scope", "period_key"}
TIMING_COLUMNS = ("scheduled_time", "deadline_date", "deadline_time")
EDITABLE = BUCKET | {"content_md", "note_md", "linked_date", "completed", "completed_date", *TIMING_COLUMNS}
CREATE_FIELDS = EDITABLE | {"source_kind", "source_ref", "markdown"}
PATCH_FIELDS = EDITABLE | {"sort_order"}
ORDER = "sort_order, created_at, id"
MAX_ORDER = 2**63 - 1
UNDO_LIMIT = 64
UNDO_TTL = 300
_OPEN_LOCK = threading.Lock()
CHECKBOX = re.compile(r"[-*]\s+\[([ xX])\](?:\s+|$)")
BULLET = re.compile(r"(?:[-*+]|[0-9]+\.)(?:\s+|$)")

SCHEMA = """
CREATE TABLE IF NOT EXISTS home_tasks (
    id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,
    period_key TEXT NOT NULL,
    linked_date TEXT,
    content_md TEXT NOT NULL,
    note_md TEXT NOT NULL,
    completed INTEGER NOT NULL CHECK (completed IN (0, 1)),
    completed_date TEXT,
    completed_at TEXT,
    source_kind TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    sort_order INTEGER NOT NULL CHECK (sort_order >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    scheduled_time TEXT,
    deadline_date TEXT,
    deadline_time TEXT,
    CHECK ((completed = 1 AND completed_date IS NOT NULL AND completed_at IS NOT NULL)
        OR (completed = 0 AND completed_date IS NULL AND completed_at IS NULL))
)
"""
INDEXES = (
    "CREATE INDEX IF NOT EXISTS home_tasks_period ON home_tasks(scope, period_key, sort_order, created_at)",
    "CREATE INDEX IF NOT EXISTS home_tasks_link ON home_tasks(linked_date)",
    "CREATE INDEX IF NOT EXISTS home_tasks_done ON home_tasks(completed_date)",
    "CREATE INDEX IF NOT EXISTS home_tasks_source ON home_tasks(source_kind, source_ref, scope, period_key)",
    """CREATE INDEX IF NOT EXISTS home_tasks_open_deadline
       ON home_tasks(deadline_date, COALESCE(deadline_time, '23:59'), id)
       WHERE completed = 0 AND deadline_date IS NOT NULL""",
)
INSERT_TASK = """
    INSERT INTO home_tasks (id, scope, period_key, linked_date, content_md, note_md,
        completed, completed_date, completed_at, source_kind, source_ref, sort_order, created_at, updated_at,
        scheduled_time, deadline_date, deadline_time)
    VALUES (:id, :scope, :period_key, :linked_date, :content_md, :note_md,
        :completed, :completed_date, :completed_at, :source_kind, :source_ref, :sort_order, :created_at, :updated_at,
        :scheduled_time, :deadline_date, :deadline_time)
"""


class HomeTaskItem(TypedDict):
    id: str
    scope: Literal["day", "week", "month", "year"]
    period_key: str
    linked_date: str | None
    content_md: str
    note_md: str
    completed: bool
    completed_date: str | None
    completed_at: str | None
    source_kind: Literal["manual", "tax_calendar"]
    source_ref: str
    sort_order: int
    created_at: str
    updated_at: str
    scheduled_time: NotRequired[str]
    deadline_date: NotRequired[str]
    deadline_time: NotRequired[str]


class HomeTaskError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message}


def _invalid(message: str, code: str = "HOME_TASK_INVALID") -> HomeTaskError:
    return HomeTaskError(422, code, message)


def _fields(body: dict, allowed: set[str]) -> None:
    if not body or body.keys() - allowed:
        raise _invalid("请提交允许的待办字段。")
    if "completed" in body and not isinstance(body["completed"], bool):
        raise _invalid("完成状态必须是布尔值。")
    if body.get("completed_date") is not None:
        _day(body["completed_date"])


def _day(value: str) -> date:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise _invalid("请填写有效的公历日期 YYYY-MM-DD。", "HOME_TASK_INVALID_DATE")


def _period(scope: str, key: str) -> None:
    if scope not in SCOPES:
        raise _invalid("请选择日、周、月或年。", "HOME_TASK_INVALID_SCOPE")
    if isinstance(key, str):
        if scope == "day":
            _day(key)
            return
        if scope == "month" and re.fullmatch(r"[0-9]{4}-[0-9]{2}", key):
            _day(key + "-01")
            return
        if scope == "year" and re.fullmatch(r"[0-9]{4}", key) and 2000 <= int(key) <= 2100:
            return
        if scope == "week" and re.fullmatch(r"[0-9]{4}-W[0-9]{2}", key):
            try:
                date.fromisocalendar(int(key[:4]), int(key[-2:]), 1)
                return
            except ValueError:
                pass
    raise _invalid("待办周期与所选维度不匹配。", "HOME_TASK_INVALID_PERIOD")


def _periods(day: date) -> dict[str, str]:
    # 跨年周必须同时使用 ISO 周年与周次，避免元旦在日历和周清单中归属不同。
    iso = day.isocalendar()
    key = day.isoformat()
    return {"day": key, "week": f"{iso.year:04d}-W{iso.week:02d}", "month": key[:7], "year": key[:4]}


def _linked(scope: str, key: str, value: str | None, *, inherited: bool = False) -> str | None:
    if scope == "day" and (value is None or inherited):
        return key
    if value is not None and _periods(_day(value))[scope] != key:
        if inherited:
            return None
        raise _invalid("关联日期必须在待办周期内。", "HOME_TASK_INVALID_DATE")
    return value


def _time(value: str | None, day: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise _invalid("请填写有效的 24 小时时间 HH:MM。", "HOME_TASK_INVALID_TIME")
    if day is None:
        raise _invalid("请先填写时间对应的日期。", "HOME_TASK_TIME_REQUIRES_DATE")
    return value


def _timing(body: dict, linked: str | None, old: dict | None = None) -> dict[str, str | None]:
    old = old or {}
    deadline = body.get("deadline_date", old.get("deadline_date"))
    if deadline is not None:
        _day(deadline)
    # 先按目标周期确定关联日。日期消失只清除继承的时刻，显式提交的时刻仍须校验。
    scheduled = _time(body.get("scheduled_time", old.get("scheduled_time") if linked else None), linked)
    due = _time(body.get("deadline_time", old.get("deadline_time") if deadline else None), deadline)
    if linked and deadline and (
        deadline < linked or (deadline == linked and scheduled and due and due < scheduled)
    ):
        raise _invalid("截止时间不能早于日程。", "HOME_TASK_DEADLINE_BEFORE_SCHEDULE")
    return {"scheduled_time": scheduled, "deadline_date": deadline, "deadline_time": due}


def _text(value: str, limit: int, field: str) -> str:
    if not isinstance(value, str) or "\x00" in value or len(value) > limit or re.search(r"[\ud800-\udfff]", value):
        raise _invalid(f"{field}格式不正确或超过 {limit} 字。")
    return value


def _content(value: str) -> str:
    if not isinstance(value, str) or "\r" in value or "\n" in value or not value.strip():
        raise _invalid("待办内容必须是非空的单行文字。")
    return _text(value.strip(), 500, "待办内容")


def _entries(body: dict) -> list[tuple[str, bool]]:
    batch = "markdown" in body
    if batch == ("content_md" in body):
        raise _invalid("请提供单条内容或 Markdown 清单中的一种。")
    raw = body["markdown" if batch else "content_md"]
    if not isinstance(raw, str) or "\x00" in raw or (not batch and ("\r" in raw or "\n" in raw)):
        raise _invalid("待办内容格式不正确。")
    entries = []
    for line in raw.splitlines() if batch else [raw]:
        line = line.strip()
        if batch and (not line or re.match(r"^#+(?:\s|$)", line)):
            continue
        completed = body.get("completed", False)
        if match := CHECKBOX.match(line):
            if batch or "completed" not in body:
                completed = match[1] != " "
            line = line[match.end():]
        elif batch:
            line = BULLET.sub("", line, count=1)
        entries.append((_content(line), completed))
        if len(entries) > 50:
            raise _invalid("每次最多导入 50 条待办。")
    if not entries:
        raise _invalid("请至少提供一条待办。")
    return entries


def _item(row: sqlite3.Row | dict) -> HomeTaskItem:
    item = dict(row)
    item["completed"] = bool(item["completed"])
    # 仅响应省略新增的空字段，撤销快照保留数据库原值。
    for name in TIMING_COLUMNS:
        if item[name] is None:
            del item[name]
    return cast(HomeTaskItem, item)


def _counts(db: sqlite3.Connection, where: str, args: tuple) -> dict:
    total, completed = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(completed), 0) FROM home_tasks" + where, args
    ).fetchone()
    return {"total": total, "completed": completed, "pending": total - completed}


def _calendar(db: sqlite3.Connection, month: str) -> dict:
    # 关联、完成和截止分别走日期索引。同日多种标记共享维度，只有关联日计入原有总数。
    rows = db.execute("""
        SELECT day, scope, SUM(linked), SUM(done), SUM(finished), SUM(scheduled), SUM(due) FROM (
            SELECT linked_date AS day, scope, 1 AS linked, completed AS done, 0 AS finished,
                   (completed = 0 AND scheduled_time IS NOT NULL) AS scheduled, 0 AS due
            FROM home_tasks WHERE linked_date BETWEEN :start AND :end
            UNION ALL
            SELECT completed_date, scope, 0, 0, 1, 0, 0
            FROM home_tasks WHERE completed_date BETWEEN :start AND :end
            UNION ALL
            SELECT deadline_date, scope, 0, 0, 0, 0, 1
            FROM home_tasks WHERE completed = 0 AND deadline_date BETWEEN :start AND :end
        ) GROUP BY day, scope ORDER BY day, scope
    """, {"start": month + "-01", "end": month + "-31"})
    days: dict[str, dict] = {}
    for day, scope, total, completed, finished, scheduled, due in rows:
        summary = days.setdefault(day, {
            "total": 0, "completed": 0, "pending": 0, "completed_on_day": 0, "scopes": [],
        })
        summary["total"] += total
        summary["completed"] += completed
        summary["pending"] += total - completed
        summary["completed_on_day"] += finished
        summary["scopes"].append(scope)
        if scheduled:
            summary["scheduled_pending"] = summary.get("scheduled_pending", 0) + scheduled
        if due:
            summary["deadline_pending"] = summary.get("deadline_pending", 0) + due
    return days


def _deadline_reminders(db: sqlite3.Connection, limit: int, offset: int) -> dict:
    # 两组共用一次本机取时，避免翻过分钟时漏项。全天截止只在次日转为逾期。
    now = datetime.now().astimezone()
    params = {"today": now.date().isoformat(), "now_hm": now.strftime("%H:%M"), "limit": limit, "offset": offset}

    def page(condition: str, direction: str) -> dict:
        where = f" FROM home_tasks WHERE completed = 0 AND deadline_date IS NOT NULL AND ({condition})"
        total = db.execute("SELECT COUNT(*)" + where, params).fetchone()[0]
        if offset >= total:
            return {"total": total, "items": []}
        rows = db.execute(f"""
            SELECT *{where}
            ORDER BY deadline_date {direction}, COALESCE(deadline_time, '23:59') {direction}, id ASC
            LIMIT :limit OFFSET :offset
        """, params)
        return {"total": total, "items": [_item(row) for row in rows]}

    return {
        "as_of": now.isoformat(timespec="seconds"),
        "overdue": page("""
            deadline_date < :today OR
            (deadline_date = :today AND deadline_time IS NOT NULL AND deadline_time < :now_hm)
        """, "DESC"),
        "upcoming": page("""
            deadline_date > :today OR
            (deadline_date = :today AND (deadline_time IS NULL OR deadline_time >= :now_hm))
        """, "ASC"),
    }


class HomeTaskService:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self._undo: dict[str, tuple[float, list[dict]]] = {}

    def close(self) -> None:
        with self._lock:
            self._undo.clear()
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _open(self) -> sqlite3.Connection:
        # 同一进程的两个应用可能同时首次打开空库。切换 WAL 时的锁升级可能直接
        # 返回 SQLITE_BUSY，不能只依赖各实例的 RLock 和 busy_timeout。
        with _OPEN_LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = sqlite3.connect(self.path, check_same_thread=False)
            db.row_factory = sqlite3.Row
            try:
                db.execute("PRAGMA busy_timeout=5000")
                db.execute("PRAGMA journal_mode=WAL")
                # 逐条执行 DDL，避免脚本隐式提交。先补齐旧表列，再建依赖它们的索引。
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute(SCHEMA)
                    columns = {row["name"] for row in db.execute("PRAGMA table_info(home_tasks)")}
                    for name in TIMING_COLUMNS:
                        if name not in columns:
                            db.execute(f"ALTER TABLE home_tasks ADD COLUMN {name} TEXT")
                    for statement in INDEXES:
                        db.execute(statement)
            except BaseException:
                db.close()
                raise
            return db

    @contextmanager
    def _session(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with self._lock:
            # 未访问首页时不打开待办库，避免独立库故障阻塞整个应用启动。
            if self._connection is None:
                self._connection = self._open()
            with self._connection as db:
                # 读快照保证列表与日历一致。跨实例写入也要先拿写锁，再查来源和分配顺序。
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    def list_tasks(
        self, *, scope: str = "", period_key: str = "", month: str = "",
        anchor_date: str = "", include_completed: bool = True,
        deadline_limit: int = 0, deadline_offset: int = 0,
    ) -> dict:
        if period_key:
            _period(scope, period_key)
        elif scope and scope not in SCOPES:
            raise _invalid("待办维度无效。", "HOME_TASK_INVALID_SCOPE")
        anchor = _day(anchor_date) if anchor_date else date.today()
        if not month:
            month = anchor_date[:7] or (period_key[:7] if scope in ("day", "month") else "") or anchor.isoformat()[:7]
        _period("month", month)
        where = ""
        args: tuple[str, ...] = ()
        if scope:
            where, args = " WHERE scope = ?", (scope,)
        if period_key:
            where, args = where + " AND period_key = ?", (scope, period_key)
        with self._session() as db:
            counts = _counts(db, where, args)
            if not include_completed:
                where += (" AND " if where else " WHERE ") + "completed = 0"
            # 只有定时任务按日期排序，否则 SQLite 会把未关联日期的任务移到手动排序之前。
            # 清单不按完成状态分组，勾选后仍在原位。
            rows = db.execute(f"""
                SELECT * FROM home_tasks{where}
                ORDER BY CASE WHEN linked_date IS NOT NULL AND scheduled_time IS NOT NULL THEN 0 ELSE 1 END,
                    CASE WHEN scheduled_time IS NOT NULL THEN linked_date END, scheduled_time, {ORDER}
            """, args)
            tasks = [_item(row) for row in rows]
            scope_counts = {
                name: {"period_key": key, **_counts(db, " WHERE scope = ? AND period_key = ?", (name, key))}
                for name, key in _periods(anchor).items()
            }
            activity = db.execute(f"""
                SELECT * FROM home_tasks WHERE linked_date = :day OR completed_date = :day
                    OR (completed = 0 AND deadline_date = :day)
                ORDER BY completed, scheduled_time IS NULL, scheduled_time,
                    CASE scope WHEN 'day' THEN 1 WHEN 'week' THEN 2
                    WHEN 'month' THEN 3 ELSE 4 END, {ORDER}
            """, {"day": anchor.isoformat()})
            result = {
                "ok": True, "tasks": tasks, "counts": counts, "scope_counts": scope_counts,
                "calendar_month": month, "calendar_days": _calendar(db, month),
                "date_activity": [_item(row) for row in activity],
            }
            if deadline_limit > 0:
                result["deadline_reminders"] = _deadline_reminders(db, deadline_limit, deadline_offset)
            return result

    @staticmethod
    def _next_order(db: sqlite3.Connection, scope: str, key: str, size: int = 1) -> int:
        last = db.execute(
            "SELECT COALESCE(MAX(sort_order), 0) FROM home_tasks WHERE scope = ? AND period_key = ?",
            (scope, key),
        ).fetchone()[0]
        if last + size > MAX_ORDER:
            raise _invalid("当前周期的排序值已达上限。")
        return last + 1

    def create(self, body: dict) -> dict:
        if "restore_token" in body:
            token = body["restore_token"]
            if len(body) != 1 or not isinstance(token, str) or not token.strip():
                raise _invalid("恢复待办时请只提交非空的撤销令牌。")
            return self._restore(token)
        _fields(body, CREATE_FIELDS)
        scope, key = body.get("scope", ""), body.get("period_key", "")
        _period(scope, key)
        linked = _linked(scope, key, body.get("linked_date"))
        timing = _timing(body, linked)
        note = _text(body.get("note_md", ""), 2000, "备注")
        kind = body.get("source_kind", "manual")
        ref = _text(body.get("source_ref", ""), 120, "来源标识")
        if kind not in ("manual", "tax_calendar") or any(unicodedata.category(c) == "Cc" for c in ref):
            raise _invalid("待办来源或来源标识无效。")
        entries = _entries(body)
        with self._session(write=True) as db:
            if "markdown" not in body and kind == "tax_calendar" and ref:
                existing = db.execute(f"""
                    SELECT * FROM home_tasks WHERE scope = ? AND period_key = ?
                        AND source_kind = ? AND source_ref = ? ORDER BY {ORDER} LIMIT 1
                """, (scope, key, kind, ref)).fetchone()
                if existing:
                    task = _item(existing)
                    return {"ok": True, "task": task, "tasks": [task], "created_count": 0, "duplicate": True}
            start = self._next_order(db, scope, key, len(entries))
            now = utc_now_text()
            done_day = body.get("completed_date") or date.today().isoformat()
            rows = [
                dict(
                    id=f"ht_{secrets.token_hex(6)}", scope=scope, period_key=key, linked_date=linked,
                    content_md=content, note_md=note, completed=completed,
                    completed_date=done_day if completed else None, completed_at=now if completed else None,
                    source_kind=kind, source_ref=ref, sort_order=order, created_at=now, updated_at=now,
                    **timing,
                )
                for order, (content, completed) in enumerate(entries, start)
            ]
            db.executemany(INSERT_TASK, rows)
            created = [_item(row) for row in rows]
            return {"ok": True, "task": created[0], "tasks": created, "created_count": len(created), "duplicate": False}

    @staticmethod
    def _get(db: sqlite3.Connection, task_id: str) -> dict:
        row = db.execute("SELECT * FROM home_tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise HomeTaskError(404, "HOME_TASK_NOT_FOUND", "找不到该待办。")
        return dict(row)

    def update(self, task_id: str, body: dict) -> dict:
        _fields(body, PATCH_FIELDS)
        with self._session(write=True) as db:
            old = self._get(db, task_id)
            scope, key = body.get("scope", old["scope"]), body.get("period_key", old["period_key"])
            _period(scope, key)
            linked = _linked(scope, key, body.get("linked_date", old["linked_date"]), inherited="linked_date" not in body)
            timing = _timing(body, linked, old)
            order = body.get("sort_order", old["sort_order"])
            if type(order) is not int or not 0 <= order <= MAX_ORDER:
                raise _invalid("排序值必须是非负整数。")
            if (scope, key) != (old["scope"], old["period_key"]) and "sort_order" not in body:
                order = self._next_order(db, scope, key)
            completed = body.get("completed", old["completed"])
            now = utc_now_text()
            # 完成日由日历选择，UTC 时间只记录勾选动作。修改备注或补记日期不能重置勾选时间。
            done_day = done_at = None
            if completed:
                done_day = body.get("completed_date") or old["completed_date"] or date.today().isoformat()
                done_at = old["completed_at"] if old["completed"] else now
            db.execute("""
                UPDATE home_tasks SET scope = :scope, period_key = :period_key, linked_date = :linked_date,
                    scheduled_time = :scheduled_time, deadline_date = :deadline_date, deadline_time = :deadline_time,
                    content_md = :content_md, note_md = :note_md, completed = :completed,
                    completed_date = :completed_date, completed_at = :completed_at, sort_order = :sort_order,
                    updated_at = :updated_at WHERE id = :id
            """, {
                "id": task_id, "scope": scope, "period_key": key, "linked_date": linked, **timing,
                "content_md": _content(body.get("content_md", old["content_md"])),
                "note_md": _text(body.get("note_md", old["note_md"]), 2000, "备注"),
                "completed": completed, "completed_date": done_day, "completed_at": done_at,
                "sort_order": order, "updated_at": now,
            })
            return {"ok": True, "task": _item(self._get(db, task_id))}

    def delete(self, task_id: str, *, with_undo: bool = False) -> dict:
        with self._lock:
            with self._session(write=True) as db:
                row = self._get(db, task_id)
                db.execute("DELETE FROM home_tasks WHERE id = ?", (task_id,))
            return {"ok": True, "deleted_id": task_id, "task": _item(row), **self._remember([row], with_undo)}

    def clear_completed(self, body: dict, *, with_undo: bool = False) -> dict:
        _fields(body, BUCKET)
        scope, key = body.get("scope", ""), body.get("period_key", "")
        _period(scope, key)
        where = " WHERE scope = ? AND period_key = ? AND completed = 1"
        with self._lock:
            with self._session(write=True) as db:
                rows = db.execute(f"SELECT * FROM home_tasks{where} ORDER BY {ORDER}", (scope, key))
                deleted = [dict(row) for row in rows]
                db.execute("DELETE FROM home_tasks" + where, (scope, key))
            return {
                "ok": True, "deleted_count": len(deleted), "deleted_tasks": [_item(row) for row in deleted],
                **self._remember(deleted, with_undo),
            }

    def _prune_undo(self, now: float) -> None:
        for token, (expires, _) in list(self._undo.items()):
            if expires <= now:
                del self._undo[token]

    def _remember(self, rows: list[dict], with_undo: bool) -> dict[str, str]:
        # 外层实例锁跨过事务提交，确保只为已提交的删除签发令牌，恢复提交后才消费。
        if not with_undo or not rows:
            return {}
        now = time.monotonic()
        self._prune_undo(now)
        if len(self._undo) >= UNDO_LIMIT:
            del self._undo[next(iter(self._undo))]
        token = secrets.token_urlsafe(24)
        self._undo[token] = (now + UNDO_TTL, rows)
        return {"undo_token": token}

    def _restore(self, token: str) -> dict:
        with self._lock:
            self._prune_undo(time.monotonic())
            if token not in self._undo:
                raise HomeTaskError(410, "HOME_TASK_UNDO_EXPIRED", "撤销已失效。")
            _, rows = self._undo[token]
            with self._session(write=True) as db:
                # 在同一写事务中先核对整批，避免与其他实例新建的同源待办冲突或部分恢复。
                for row in rows:
                    conflict = db.execute("""
                        SELECT 1 FROM home_tasks WHERE id = :id
                            OR (:source_kind = 'tax_calendar' AND source_kind = 'tax_calendar'
                                AND scope = :scope AND period_key = :period_key AND source_ref = :source_ref)
                        LIMIT 1
                    """, row).fetchone()
                    if conflict:
                        raise HomeTaskError(409, "HOME_TASK_UNDO_CONFLICT", "已存在相同标识或来源的待办，无法恢复。")
                db.executemany(INSERT_TASK, rows)
            del self._undo[token]
            restored = [_item(row) for row in rows]
            return {"ok": True, "restored_count": len(restored), "tasks": restored, "task": restored[0]}
