from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from invoice_hub.domain.models import utc_now_text

FIRST_OPENED_AT = "app.first_opened_at"


def valid_opened_at(raw: str, now: datetime) -> datetime | None:
    """Only timezone-aware instants can be compared with the local clock safely."""
    try:
        stamp = datetime.fromisoformat(raw)
        if stamp.tzinfo is None:
            return None
        stamp = stamp.astimezone(UTC)
        return stamp if stamp <= now else None
    except (TypeError, ValueError, OverflowError):
        return None


class SQLiteRepository:
    """任务、事件、设置和缓存仓库；不存发票主数据。"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def session(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS tasks (
                  task_id TEXT PRIMARY KEY,
                  task_type TEXT NOT NULL,
                  status TEXT NOT NULL,
                  detail_json TEXT NOT NULL,
                  requested_at TEXT NOT NULL,
                  completed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT,
                  event_type TEXT NOT NULL,
                  task_id TEXT,
                  payload_json TEXT NOT NULL,
                  error_json TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cache (
                  key TEXT PRIMARY KEY,
                  payload_json TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notifications (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  category TEXT NOT NULL DEFAULT 'info',
                  title TEXT NOT NULL,
                  message TEXT NOT NULL,
                  payload_json TEXT NOT NULL DEFAULT '{}',
                  read INTEGER NOT NULL DEFAULT 0,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_notifications_read_id ON notifications(read, id DESC);
                """
            )

    def get_setting(self, key: str, default: str = "") -> str:
        with self.session() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO settings(key, value, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, utc_now_text()),
            )

    def set_json_setting(self, key: str, value: Any) -> None:
        self.set_setting(key, json.dumps(value, ensure_ascii=False))

    def get_json_setting(self, key: str, default: Any = None) -> Any:
        raw = self.get_setting(key, "")
        if not raw:
            return default
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return default

    def ensure_first_opened_at(self) -> str | None:
        """Backfill once, before this launch adds its own events."""
        with self.session() as conn:
            query = "SELECT value FROM settings WHERE key = ?"
            saved = conn.execute(query, (FIRST_OPENED_AT,)).fetchone()
            if saved is None:
                now = datetime.now(UTC)
                # Compare instants, not ISO strings with different offsets. Only upgrades scan history.
                events = conn.execute("SELECT created_at FROM events")
                earliest = min(
                    ((stamp, row["created_at"]) for row in events
                     if (stamp := valid_opened_at(row["created_at"], now)) is not None),
                    default=None,
                )
                candidate = earliest[1] if earliest else now.isoformat()
                conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES(?, ?, ?)",
                    (FIRST_OPENED_AT, candidate, utc_now_text()),
                )
                # Another process may have won the insert. Never overwrite or return our losing value.
                saved = conn.execute(query, (FIRST_OPENED_AT,)).fetchone()
            if saved and valid_opened_at(saved["value"], datetime.now(UTC)) is not None:
                return saved["value"]
            return None

    def create_task(self, task_id: str, task_type: str, status: str, detail: dict | None = None) -> dict:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO tasks(task_id, task_type, status, detail_json, requested_at, completed_at)
                VALUES(?, ?, ?, ?, ?, NULL)
                """,
                (task_id, task_type, status, json.dumps(detail or {}, ensure_ascii=False), utc_now_text()),
            )
        return self.get_task(task_id)

    def update_task(self, task_id: str, status: str, detail: dict | None = None, completed: bool = False) -> dict:
        with self.session() as conn:
            row = conn.execute("SELECT detail_json FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(task_id)
            merged = json.loads(row["detail_json"] or "{}")
            merged.update(detail or {})
            conn.execute(
                "UPDATE tasks SET status=?, detail_json=?, completed_at=? WHERE task_id=?",
                (status, json.dumps(merged, ensure_ascii=False), utc_now_text() if completed else None, task_id),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict:
        with self.session() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return {
            "task_id": row["task_id"],
            "task_type": row["task_type"],
            "status": row["status"],
            "detail": json.loads(row["detail_json"] or "{}"),
            "requested_at": row["requested_at"],
            "completed_at": row["completed_at"],
        }

    def append_event(self, event_type: str, payload: dict | None = None, error: dict | None = None, task_id: str | None = None) -> dict:
        now = utc_now_text()
        with self.session() as conn:
            cursor = conn.execute(
                """
                INSERT INTO events(event_type, task_id, payload_json, error_json, created_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    task_id,
                    json.dumps(payload or {}, ensure_ascii=False),
                    json.dumps(error or {}, ensure_ascii=False),
                    now,
                ),
            )
            seq = int(cursor.lastrowid)
        return {"seq": seq, "event_type": event_type, "task_id": task_id, "payload": payload or {}, "error": error or {}, "ts": now}

    def list_events_after(self, after_seq: int, limit: int = 100) -> list[dict]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE seq > ? ORDER BY seq ASC LIMIT ?",
                (after_seq, limit),
            ).fetchall()
        return [
            {
                "seq": int(row["seq"]),
                "event_type": row["event_type"],
                "task_id": row["task_id"],
                "payload": json.loads(row["payload_json"] or "{}"),
                "error": json.loads(row["error_json"] or "{}"),
                "ts": row["created_at"],
            }
            for row in rows
        ]

    def scoped_event_headers(self, after_seq: int, target_id: str, types: tuple[str, ...], limit: int,
                             *, newest: bool = False) -> list[dict]:
        if not types:
            return []
        placeholders = ",".join("?" for _ in types)
        order = "DESC" if newest else "ASC"
        with self.session() as conn:
            # SQLite performs the scope filter before the limit. Other targets and
            # unrelated events cannot crowd out the subscribed target or reach MCP.
            rows = conn.execute(
                f"SELECT seq, event_type, created_at AS ts FROM events WHERE seq > ? "
                f"AND event_type IN ({placeholders}) "
                "AND CASE WHEN json_valid(payload_json) THEN json_extract(payload_json, '$.target_id') END = ? "
                f"ORDER BY seq {order} LIMIT ?",
                (after_seq, *types, target_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_agent_activity(self, before_seq: int | None, limit: int, types: tuple[str, ...]) -> list[dict]:
        with self.session() as conn:
            placeholders = ",".join("?" for _ in types)
            cursor_filter = "AND seq < ? " if before_seq is not None else ""
            params = (*types, before_seq, limit) if before_seq is not None else (*types, limit)
            rows = conn.execute(
                f"SELECT seq, event_type, payload_json, created_at AS ts FROM events "
                f"WHERE event_type IN ({placeholders}) {cursor_filter}ORDER BY seq DESC LIMIT ?",
                params,
            ).fetchall()
        return [dict(seq=row["seq"], event_type=row["event_type"], ts=row["ts"],
                     payload=json.loads(row["payload_json"])) for row in rows]

    def event_bounds(self) -> dict[str, int]:
        with self.session() as conn:
            row = conn.execute("SELECT COALESCE(MIN(seq), 0) min_seq, COALESCE(MAX(seq), 0) max_seq FROM events").fetchone()
        return {"min_seq": int(row["min_seq"]), "max_seq": int(row["max_seq"])}

    @staticmethod
    def _row_to_notification(row: sqlite3.Row) -> dict:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        return {
            "id": int(row["id"]),
            "category": str(row["category"] or "info"),
            "title": str(row["title"] or ""),
            "message": str(row["message"] or ""),
            "payload": payload if isinstance(payload, dict) else {},
            "read": bool(row["read"]),
            "created_at": str(row["created_at"] or ""),
        }

    def unread_notification_count(self) -> int:
        with self.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE read = 0").fetchone()
        return int(row["cnt"]) if row else 0

    def create_notification(
        self,
        title: str,
        message: str,
        *,
        category: str = "info",
        payload: dict | None = None,
        max_items: int = 200,
    ) -> dict:
        now = utc_now_text()
        with self.session() as conn:
            cursor = conn.execute(
                """
                INSERT INTO notifications(category, title, message, payload_json, read, created_at)
                VALUES(?, ?, ?, ?, 0, ?)
                """,
                (
                    str(category or "info"),
                    str(title or ""),
                    str(message or ""),
                    json.dumps(payload or {}, ensure_ascii=False),
                    now,
                ),
            )
            new_id = int(cursor.lastrowid)
            if max_items > 0:
                conn.execute(
                    "DELETE FROM notifications WHERE id NOT IN (SELECT id FROM notifications ORDER BY id DESC LIMIT ?)",
                    (int(max_items),),
                )
            row = conn.execute("SELECT * FROM notifications WHERE id = ?", (new_id,)).fetchone()
            unread_row = conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE read = 0").fetchone()
        item = self._row_to_notification(row) if row is not None else {
            "id": new_id,
            "category": str(category or "info"),
            "title": str(title or ""),
            "message": str(message or ""),
            "payload": payload or {},
            "read": False,
            "created_at": now,
        }
        item["unread_count"] = int(unread_row["cnt"]) if unread_row else 1
        return item

    def list_notifications(self, limit: int = 50) -> dict:
        bounded = max(1, min(200, int(limit or 50)))
        with self.session() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications ORDER BY id DESC LIMIT ?",
                (bounded,),
            ).fetchall()
            unread_row = conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE read = 0").fetchone()
        return {
            "items": [self._row_to_notification(row) for row in rows],
            "unread_count": int(unread_row["cnt"]) if unread_row else 0,
        }

    def mark_notifications_read(self, ids: list[int] | None = None) -> int:
        with self.session() as conn:
            if ids is None:
                conn.execute("UPDATE notifications SET read = 1 WHERE read = 0")
            else:
                clean_ids = [int(item) for item in ids if int(item) > 0]
                if clean_ids:
                    placeholders = ",".join("?" for _ in clean_ids)
                    conn.execute(f"UPDATE notifications SET read = 1 WHERE id IN ({placeholders})", clean_ids)
            unread_row = conn.execute("SELECT COUNT(*) AS cnt FROM notifications WHERE read = 0").fetchone()
        return int(unread_row["cnt"]) if unread_row else 0

    def clear_notifications(self) -> int:
        with self.session() as conn:
            conn.execute("DELETE FROM notifications")
        return 0
