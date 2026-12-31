"""合成待办与隔离运行目录，覆盖页面请求、独立存储和跨期统计。"""

import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, date, datetime
from threading import Barrier
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services import home_tasks
from invoice_hub.services.about import AboutService
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.services.home_tasks import HomeTaskService

URL = "/api/v1/workspace/tasks"
CLEAR = URL + "/clear-completed"
DAY = "2027-01-01"
PERIODS = {"day": DAY, "week": "2026-W53", "month": "2027-01", "year": "2027"}
DAILY = {"scope": "day", "period_key": DAY}
SINGLE = {**DAILY, "content_md": "合成任务"}
TIMING = {"scheduled_time": "09:00", "deadline_date": DAY, "deadline_time": "17:30"}


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    monkeypatch.setattr(BackgroundSyncService, "run_background_diagnostics", lambda *a, **k: None)
    monkeypatch.setattr(AboutService, "schedule_background_update_check", lambda self: False)

    def make(watch="empty"):
        config = tmp_path / "fixture.json"
        config.write_text(json.dumps({"watch_dir": watch, "runtime_dir": "runtime"}), encoding="utf-8")
        return create_app(tmp_path, config_path=str(config))

    return make


@pytest.fixture
def client(app_factory):
    with TestClient(app_factory()) as http:
        yield http


def create(client, scope="day", **fields):
    payload = {**SINGLE, "scope": scope, "period_key": PERIODS[scope], **fields}
    response = client.post(URL, json=payload)
    assert response.status_code == 201, response.text
    item = response.json()["task"]
    assert response.json() == {"ok": True, "task": item, "tasks": [item], "created_count": 1, "duplicate": False}
    return item


def patch(client, item, **fields):
    response = client.patch(f"{URL}/{item['id']}", json=fields)
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    return response.json()["task"]


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


@pytest.mark.parametrize("scope,key", PERIODS.items())
def test_task_lifecycle(client, monkeypatch, scope, key):
    bucket = {"scope": scope, "period_key": key}
    first = create(client, scope, content_md="  - [ ] **测试**  ")
    other = create(client, scope, content_md="下一条")
    assert re.fullmatch(r"ht_[0-9a-f]{12}", first["id"])
    assert datetime.fromisoformat(first["created_at"]).tzinfo == UTC
    assert first == {
        **bucket, "id": first["id"], "linked_date": DAY if scope == "day" else None,
        "content_md": "**测试**", "note_md": "", "completed": False, "completed_date": None,
        "completed_at": None, "source_kind": "manual", "source_ref": "", "sort_order": first["sort_order"],
        "created_at": first["created_at"], "updated_at": first["created_at"],
    }
    assert first["completed"] is False
    assert other["sort_order"] == first["sort_order"] + 1
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-04T01:00:00Z")
    done = patch(client, first, content_md=" 修改 ", note_md="a\nb", linked_date=DAY, completed=True)
    assert done == {
        **first, "content_md": "修改", "note_md": "a\nb", "linked_date": DAY, "completed": True,
        "completed_at": "2027-01-04T01:00:00Z", "completed_date": date.today().isoformat(),
        "updated_at": "2027-01-04T01:00:00Z",
    }
    assert client.get(URL, params=bucket).json()["tasks"] == [done, other]
    filtered = client.get(URL, params={**bucket, "include_completed": False}).json()
    assert filtered["tasks"] == [other]
    assert filtered["counts"] == {"total": 2, "pending": 1, "completed": 1}
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-05T01:00:00Z")
    revised = patch(client, done, completed_date="2027-02-01")
    assert revised["completed_at"] == done["completed_at"]
    assert revised["completed_date"] == "2027-02-01"
    pending = patch(client, revised, completed=False)
    assert pending["completed"] is False
    assert pending["completed_date"] is pending["completed_at"] is None
    moved = patch(client, other, sort_order=0)
    assert client.get(URL, params=bucket).json()["tasks"] == [moved, pending]


def test_calendar_and_activity_independent_of_task_filter(client):
    year = create(client, "year", completed=True, completed_date=DAY)
    month = create(client, "month", linked_date=DAY)
    week = create(client, "week", linked_date="2026-12-31", completed=True, completed_date=DAY)
    day = create(client, linked_date=None, completed=True, completed_date=DAY)
    pending = create(client)
    later = create(client, "month", linked_date=DAY, completed=True, completed_date="2027-01-03")
    create(client, "week", period_key="2027-W01")
    data = client.get(URL, params={**DAILY, "date": DAY, "include_completed": False}).json()
    assert data["tasks"] == [pending]
    assert data["calendar_month"] == "2027-01"
    assert data["calendar_days"] == {
        DAY: {"total": 4, "completed": 2, "pending": 2, "completed_on_day": 3,
              "scopes": ["day", "month", "week", "year"]},
        "2027-01-03": {"total": 0, "completed": 0, "pending": 0, "completed_on_day": 1, "scopes": ["month"]},
    }
    assert data["date_activity"] == [pending, month, day, week, later, year]
    assert data["scope_counts"] == {
        "day": {"period_key": DAY, "total": 2, "pending": 1, "completed": 1},
        "week": {"period_key": "2026-W53", "total": 1, "pending": 0, "completed": 1},
        "month": {"period_key": "2027-01", "total": 2, "pending": 1, "completed": 1},
        "year": {"period_key": "2027", "total": 1, "pending": 0, "completed": 1},
    }
    dec = client.get(URL, params={"date": DAY, "month": "2026-12", "scope": "week"}).json()
    assert dec["calendar_days"] == {
        "2026-12-31": {"total": 1, "completed": 1, "pending": 0, "completed_on_day": 0, "scopes": ["week"]}
    }
    assert dec["date_activity"] == data["date_activity"]
    assert dec["counts"] == {"total": 2, "pending": 1, "completed": 1}
    assert client.get(URL, params=DAILY).json()["calendar_month"] == "2027-01"
    assert client.get(URL, params={**DAILY, "date": "2026-12-31"}).json()["calendar_month"] == "2026-12"
    assert client.get(URL, params={"scope": "month", "period_key": "2028-02"}).json()["calendar_month"] == "2028-02"
    default = client.get(URL).json()
    assert default["calendar_month"] == date.today().isoformat()[:7]
    assert default["scope_counts"]["day"]["period_key"] == date.today().isoformat()
    assert default["counts"] == {"total": 7, "pending": 3, "completed": 4}


def test_move_between_periods(client):
    task = create(client)
    week = patch(client, task, scope="week", period_key="2026-W53")
    assert week["linked_date"] == DAY
    unlinked = patch(client, week, period_key="2027-W01")
    assert unlinked["linked_date"] is None
    day = patch(client, unlinked, scope="day", period_key="2027-01-06")
    assert day["linked_date"] == "2027-01-06"
    changed = patch(client, day, period_key="2027-02-01")
    assert changed["linked_date"] == "2027-02-01"
    response = client.patch(f"{URL}/{task['id']}", json={"period_key": DAY, "linked_date": "2027-02-01"})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "HOME_TASK_INVALID_DATE"
    assert client.get(URL).json()["tasks"] == [changed]


def test_ties_and_completion_history(client, monkeypatch):
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-01T12:00:00Z")
    first = create(client)
    second = patch(client, create(client), sort_order=first["sort_order"])
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-02T12:00:00Z")
    third = patch(client, create(client), sort_order=first["sort_order"])
    expected = sorted([first, second], key=lambda task: task["id"]) + [third]
    assert client.get(URL).json()["tasks"] == expected
    done = patch(client, third, completed=True, completed_date="2027-02-01")
    params = {"date": "2027-02-01", "include_completed": False}
    data = client.get(URL, params=params).json()
    assert data["tasks"] == expected[:2]
    assert data["date_activity"] == [done]
    assert data["calendar_days"]["2027-02-01"]["completed_on_day"] == 1
    patch(client, done, completed=False, completed_date=None)
    cleared = client.get(URL, params=params).json()
    assert cleared["calendar_days"] == {} and cleared["date_activity"] == []


def test_markdown_import(client):
    markdown = "# 标题\r\n\r\n- [ ] 甲\n- [x] 乙\n* [X] 丙\n* [ ] 丁\n- 戊\n* 己\n+ 庚\n1. 辛\n普通项"
    response = client.post(URL, json={**DAILY, "markdown": markdown, "completed_date": DAY})
    assert response.status_code == 201
    data = response.json()
    tasks = data["tasks"]
    assert data["task"] == tasks[0]
    assert data["created_count"] == 9 and data["duplicate"] is False
    assert [item["content_md"] for item in tasks] == [*list("甲乙丙丁戊己庚辛"), "普通项"]
    for index, item in enumerate(tasks):
        checked = index in (1, 2)
        assert item["completed"] is checked
        assert item["completed_date"] == (DAY if checked else None)
        assert bool(item["completed_at"]) is checked
    for invalid in ("# 标题\n\n", "条目\n" * 51, "第一行\n" + "字" * 501, "- [x] "):
        assert client.post(URL, json={**DAILY, "markdown": invalid}).status_code == 422
    assert client.get(URL).json()["tasks"] == tasks
    assert client.post(URL, json={**DAILY, "markdown": "条目\n" * 50}).json()["created_count"] == 50
    inferred = create(client, content_md=" * [X] 单条 ")
    assert inferred["content_md"] == "单条" and inferred["completed_date"] == date.today().isoformat()
    assert create(client, content_md="- [x] 覆盖", completed=False)["completed"] is False


def test_validation_and_unknown_fields(client):
    for params in [
        {"scope": "quarter"}, {"period_key": DAY}, {"month": "2026-13"}, {"month": "2027-1"},
        {"date": "2026-02-30"}, {"date": "20270101"}, {"scope": "day", "period_key": "2027-W01-1"},
        {"scope": "week", "period_key": "2025-W53"}, {"scope": "week", "period_key": "2026-W1"},
        {"scope": "month", "period_key": "0000-01"}, {"scope": "year", "period_key": "1999"},
        {"scope": "year", "period_key": "2101"},
    ]:
        assert client.get(URL, params=params).status_code == 422, params
        if "scope" in params:
            assert client.post(URL, json={**SINGLE, **params}).status_code == 422, params
    for scope, outside in [("day", "2027-01-02"), ("week", "2027-01-04"), ("month", "2027-02-01"), ("year", "2026-12-31")]:
        response = client.post(URL, json={**SINGLE, "scope": scope, "period_key": PERIODS[scope], "linked_date": outside})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "HOME_TASK_INVALID_DATE"
    for field in [
        {"extra": True}, {"markdown": "甲"}, {"completed": 1}, {"completed": "false"}, {"scope": []},
        {"completed": True, "completed_date": "2027-02-29"}, {"source_kind": "other"},
        {"source_ref": "a\tb"}, {"source_ref": "字" * 121}, {"note_md": "字" * 2001},
        {"note_md": "\x00"}, {"period_key": None}, {"linked_date": ""}, {"sort_order": 1},
        *({"content_md": value} for value in [None, 1, " ", "字" * 501, "a\x00b", "a\rb", "a\n"]),
    ]:
        assert client.post(URL, json={**SINGLE, **field}).status_code == 422, field
    assert client.post(URL, json=DAILY).status_code == 422
    assert client.get(URL).json()["tasks"] == []
    task = create(client, content_md="字" * 500, note_md="字" * 2000, source_ref="字" * 120)
    for body in [
        {}, {"completed": 0}, {"source_kind": "manual"}, {"source_ref": "other"}, {"content_md": " "},
        {"note_md": None}, {"completed_date": "2027-02-30"}, {"linked_date": "2027-01-02"},
        *({"sort_order": value} for value in [True, -1, 0.5, "1", 2**63]),
    ]:
        assert client.patch(f"{URL}/{task['id']}", json=body).status_code == 422, body
    for body in [{}, {"scope": "day"}, {"period_key": DAY}, {**DAILY, "all": True}, {**DAILY, "period_key": "bad"}]:
        assert client.post(CLEAR, json=body).status_code == 422
    assert client.get(URL).json()["tasks"] == [task]


def test_body_origin_and_cache(client):
    for method, path in [("POST", URL), ("PATCH", URL + "/id"), ("POST", CLEAR), ("DELETE", URL + "/id")]:
        response = client.request(method, path, headers={"Origin": "https://other.invalid"})
        assert response.status_code == 403
        assert response.headers["cache-control"] == "private, no-store"
        if method == "DELETE":
            continue
        for content, expected in [
            ('{"scope":"day","scope":"month"}', 400), ('{"a":{"b":1,"b":2}}', 400),
            ("[]", 400), ("null", 400), ("{", 400), ('{"sort_order":NaN}', 400),
            (" " * (64 * 1024 - 2) + "{}", 422), (" " * (64 * 1024 + 1), 413),
        ]:
            response = client.request(method, path, content=content, headers={"Content-Type": "application/json; charset=utf-8"})
            assert response.status_code == expected
        assert client.request(method, path, content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.get(URL).headers["cache-control"] == "private, no-store"
    response = client.post(URL, json=SINGLE, headers={"Origin": "http://testserver"})
    assert response.status_code == 201
    assert response.headers["cache-control"] == "private, no-store"


def test_calendar_idempotency(client):
    source = {"source_kind": "tax_calendar", "source_ref": "synthetic-event"}
    item = create(client, **source)
    duplicate = client.post(URL, json={**SINGLE, **source, "content_md": "另一个标题"})
    assert duplicate.status_code == 200
    assert duplicate.json() == {"ok": True, "task": item, "tasks": [item], "created_count": 0, "duplicate": True}
    create(client, "month", **source)
    create(client, period_key="2027-01-02", **source)
    for _ in range(2):
        create(client, source_ref=source["source_ref"])
        create(client, source_kind="tax_calendar")
    assert client.get(URL).json()["counts"]["total"] == 7


def test_delete_and_clear_completed(client):
    pending = create(client)
    done = create(client, completed=True)
    week = create(client, "week", completed=True, linked_date=DAY)
    other = create(client, period_key="2027-01-02", completed=True, completed_date=DAY)
    cleared = client.post(CLEAR, json=DAILY)
    assert cleared.status_code == 200
    assert cleared.json() == {"ok": True, "deleted_count": 1, "deleted_tasks": [done]}
    assert client.post(CLEAR, json=DAILY).json()["deleted_count"] == 0
    path = f"{URL}/{pending['id']}"
    deleted = client.delete(path)
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True, "deleted_id": pending["id"], "task": pending}
    for response in (client.delete(path), client.patch(path, json={"completed": True})):
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "HOME_TASK_NOT_FOUND"
    assert {item["id"] for item in client.get(URL).json()["tasks"]} == {week["id"], other["id"]}


def test_persistent_local_state(app_factory, tmp_path):
    app = app_factory()
    path = tmp_path / "runtime" / "local_state" / "home_tasks.sqlite3"
    with TestClient(app) as client:
        item = create(client, completed=True, completed_date=DAY)
        assert path.is_file()
        connection = app.state.home_tasks._connection
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")
    with closing(HomeTaskService(path)) as service:
        assert service.list_tasks()["tasks"] == [item]
    with TestClient(app_factory("another-empty")) as client:
        assert client.get(URL).json()["tasks"] == [item]


def test_concurrent_order_and_calendar_deduplication(tmp_path):
    path = tmp_path / "tasks.sqlite3"
    with closing(HomeTaskService(path)) as first, closing(HomeTaskService(path)) as second:
        services = [first, second]
        source = {**SINGLE, "source_kind": "tax_calendar", "source_ref": "synthetic"}
        start_together = Barrier(2, timeout=5)

        def submit(i):
            if i < 2:
                start_together.wait()
            return services[i % 2].create(source if i < 12 else SINGLE)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(submit, range(24)))
        assert sum(r["created_count"] for r in results[:12]) == 1
        assert len({r["task"]["id"] for r in results[:12]}) == 1
        items = first.list_tasks()["tasks"]
        assert len(items) == 13
        start = items[0]["sort_order"]
        assert [task["sort_order"] for task in items] == list(range(start, start + 13))


def test_batch_rolls_back_on_storage_failure(tmp_path, monkeypatch):
    with closing(HomeTaskService(tmp_path / "tasks.sqlite3")) as service:
        monkeypatch.setattr(home_tasks.secrets, "token_hex", lambda size: "a" * (2 * size))
        with pytest.raises(sqlite3.IntegrityError):
            service.create({**DAILY, "markdown": "甲\n乙"})
        assert service.list_tasks()["tasks"] == []


@pytest.fixture
def legacy_db(tmp_path):
    path = tmp_path / "runtime" / "local_state" / "home_tasks.sqlite3"
    path.parent.mkdir(parents=True)
    # 用独立的 14 列定义模拟升级前的文件，避免测试随生产 schema 同步变化。
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE home_tasks (
                id TEXT PRIMARY KEY, scope TEXT NOT NULL, period_key TEXT NOT NULL, linked_date TEXT,
                content_md TEXT NOT NULL, note_md TEXT NOT NULL,
                completed INTEGER NOT NULL CHECK (completed IN (0, 1)), completed_date TEXT, completed_at TEXT,
                source_kind TEXT NOT NULL, source_ref TEXT NOT NULL,
                sort_order INTEGER NOT NULL CHECK (sort_order >= 0), created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                CHECK ((completed = 1 AND completed_date IS NOT NULL AND completed_at IS NOT NULL)
                    OR (completed = 0 AND completed_date IS NULL AND completed_at IS NULL))
            )
        """)
        db.execute("CREATE INDEX home_tasks_period ON home_tasks(scope, period_key, sort_order, created_at)")
        db.execute("CREATE INDEX home_tasks_link ON home_tasks(linked_date)")
        db.execute("CREATE INDEX home_tasks_done ON home_tasks(completed_date)")
        db.execute("CREATE INDEX home_tasks_source ON home_tasks(source_kind, source_ref, scope, period_key)")
        db.execute("""
            INSERT INTO home_tasks VALUES (
                'ht_0123456789ab', 'day', ?, ?, '旧待办', '合成备注', 1, ?, '2027-01-01T04:00:00Z',
                'tax_calendar', 'legacy-event', 37, '2026-12-31T08:00:00Z', '2027-01-01T04:03:00Z'
            )
        """, (DAY, DAY, DAY))
        original = dict(db.execute("SELECT * FROM home_tasks").fetchone())
    return path, original


def test_legacy_migration_is_lossless_and_idempotent(legacy_db):
    path, original = legacy_db
    assert len(original) == 14
    with closing(HomeTaskService(path)) as service:
        assert service.list_tasks()["tasks"] == [original]
        added = service.create({**SINGLE, **TIMING})["task"]
        assert added["sort_order"] == 38
        version = service._connection.execute("PRAGMA schema_version").fetchone()[0]
    with closing(HomeTaskService(path)) as reopened:
        assert reopened.list_tasks()["tasks"] == [added, original]
        db = reopened._connection
        assert db.execute("PRAGMA schema_version").fetchone()[0] == version
        columns = db.execute("PRAGMA table_info(home_tasks)").fetchall()
        assert len(columns) == 17
        assert {col["name"]: (col["type"], col["notnull"]) for col in columns[14:]} == {
            "scheduled_time": ("TEXT", 0), "deadline_date": ("TEXT", 0), "deadline_time": ("TEXT", 0),
        }
        assert dict(db.execute("SELECT * FROM home_tasks WHERE id = ?", (original["id"],)).fetchone()) == {
            **original, "scheduled_time": None, "deadline_date": None, "deadline_time": None,
        }
        assert {row["name"]: row["partial"] for row in db.execute("PRAGMA index_list(home_tasks)")
                if row["origin"] == "c"} == {
            "home_tasks_period": 0, "home_tasks_link": 0, "home_tasks_done": 0, "home_tasks_source": 0,
            "home_tasks_open_deadline": 1,
        }
        plan = db.execute("""
            EXPLAIN QUERY PLAN SELECT * FROM home_tasks WHERE completed = 0 AND deadline_date IS NOT NULL
            ORDER BY deadline_date, COALESCE(deadline_time, '23:59'), id
        """)
        assert any("home_tasks_open_deadline" in row["detail"] for row in plan)
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute("UPDATE home_tasks SET completed_at = NULL WHERE completed = 1")


def test_failed_migration_rolls_back_all_columns(legacy_db):
    path, original = legacy_db
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE home_tasks_open_deadline (id TEXT)")
    with closing(HomeTaskService(path)) as service:
        with pytest.raises(sqlite3.OperationalError, match="home_tasks_open_deadline"):
            service.list_tasks()
        assert service._connection is None
        with closing(sqlite3.connect(path)) as db:
            assert len(db.execute("PRAGMA table_info(home_tasks)").fetchall()) == 14
            db.execute("DROP TABLE home_tasks_open_deadline")
            db.execute("ALTER TABLE home_tasks ADD COLUMN deadline_time TEXT")
        assert service.list_tasks()["tasks"] == [original]


def test_schedule_deadline_and_markdown_import(client):
    task = create(client, **TIMING)
    assert {name: task[name] for name in TIMING} == TIMING
    equal = patch(client, task, deadline_time="09:00")
    assert equal["scheduled_time"] == equal["deadline_time"] == "09:00"
    assert "scheduled_time" not in patch(client, equal, scheduled_time=None)
    timing = {"scheduled_time": "23:59", "deadline_date": "2027-02-01", "deadline_time": "00:00"}
    response = client.post(URL, json={
        "scope": "month", "period_key": "2027-01", "linked_date": DAY, "markdown": "- [ ] 待办\n- [x] 完成", **timing,
    })
    assert response.status_code == 201
    pending, done = response.json()["tasks"]
    assert not pending["completed"] and done["completed_at"]
    for item in (pending, done):
        assert {name: item[name] for name in timing} == timing
    assert client.get(URL, params={"scope": "month"}).json()["tasks"] == [pending, done]
    invalid = {**DAILY, "markdown": "甲\n乙", "deadline_date": "2026-12-31"}
    assert_error(client.post(URL, json=invalid), 422, "HOME_TASK_DEADLINE_BEFORE_SCHEDULE")
    assert client.get(URL).json()["counts"]["total"] == 3


def test_invalid_timing_never_writes(client):
    bucket = {"scope": "month", "period_key": PERIODS["month"]}
    original = create(client, **bucket)
    invalid = [
        ({field: value}, "HOME_TASK_INVALID_TIME")
        for field in ("scheduled_time", "deadline_time")
        for value in ("", "9:00", "00:0", "24:00", "12:60", "10:30:00", "12:00 ", "０９:００", 0, False, [])
    ]
    invalid.extend(
        ({"deadline_date": value}, "HOME_TASK_INVALID_DATE")
        for value in ("", "2027-02-29", "20270101", "2027-1-01", "2027-01-01T00:00", 20270101)
    )
    invalid.extend([
        ({"scheduled_time": "00:00"}, "HOME_TASK_TIME_REQUIRES_DATE"),
        ({"deadline_time": "23:59"}, "HOME_TASK_TIME_REQUIRES_DATE"),
        ({"linked_date": DAY, "deadline_date": "2026-12-31"}, "HOME_TASK_DEADLINE_BEFORE_SCHEDULE"),
        ({"linked_date": DAY, **TIMING, "deadline_time": "08:59"}, "HOME_TASK_DEADLINE_BEFORE_SCHEDULE"),
        ({"completed": True, "completed_at": "2027-01-02T00:00:00Z"}, "HOME_TASK_INVALID"),
    ])
    for fields, code in invalid:
        assert_error(client.post(URL, json={**SINGLE, **bucket, **fields}), 422, code)
        assert_error(client.patch(f"{URL}/{original['id']}", json=fields), 422, code)
    assert client.get(URL).json()["tasks"] == [original]


def test_patch_timing_merges_dates_before_validation(client):
    task = create(client, "week", linked_date=DAY, **TIMING)
    path = f"{URL}/{task['id']}"
    for fields in (
        {"deadline_date": None, "deadline_time": "11:20"},
        {"linked_date": None, "scheduled_time": "10:00"},
        {"period_key": "2027-W01", "scheduled_time": "10:00"},
    ):
        assert_error(client.patch(path, json=fields), 422, "HOME_TASK_TIME_REQUIRES_DATE")
    for fields in (
        {"linked_date": "2027-01-02"}, {"scheduled_time": "17:31"}, {"deadline_time": "08:59"},
        {"scope": "day", "period_key": "2027-01-02"},
    ):
        assert_error(client.patch(path, json=fields), 422, "HOME_TASK_DEADLINE_BEFORE_SCHEDULE")
    assert client.get(URL).json()["tasks"] == [task]
    extended = patch(client, task, deadline_date="2027-03-01")
    assert extended["deadline_time"] == "17:30" and extended["scheduled_time"] == "09:00"
    all_day = patch(client, task, deadline_date="2027-01-03", deadline_time=None)
    assert all_day["deadline_date"] == "2027-01-03" and "deadline_time" not in all_day
    patch(client, task, deadline_time="10:00")
    no_deadline = patch(client, task, deadline_date=None)
    assert "deadline_date" not in no_deadline and "deadline_time" not in no_deadline
    assert no_deadline["scheduled_time"] == "09:00"
    unlinked = patch(client, task, linked_date=None)
    assert unlinked["linked_date"] is None and "scheduled_time" not in unlinked
    patch(client, task, linked_date=DAY, **TIMING)
    moved = patch(client, task, period_key="2027-W01")
    assert moved["linked_date"] is None and "scheduled_time" not in moved
    assert moved["deadline_date"] == DAY and moved["deadline_time"] == "17:30"
    assert client.get(URL).json()["tasks"] == [moved]


def test_timed_task_order_and_completion_clock(client, monkeypatch):
    untimed = create(client)
    afternoon = create(client, scheduled_time="14:00")
    manual = patch(client, create(client), sort_order=0)
    morning = create(client, scheduled_time="00:00")
    tied = create(client, scheduled_time="14:00")
    assert client.get(URL).json()["tasks"] == [morning, afternoon, tied, manual, untimed]

    first_time = "2027-01-01T03:00:00Z"
    second_time = "2027-01-04T05:32:12Z"
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: first_time)
    done = patch(client, morning, completed=True, completed_date=DAY)
    assert done["completed_at"] == first_time and done["completed_date"] == DAY
    assert client.get(URL).json()["tasks"] == [done, afternoon, tied, manual, untimed]
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: second_time)
    revised = patch(client, done, deadline_date=DAY, completed=True, note_md="补记")
    assert revised["completed_at"] == first_time and revised["updated_at"] == second_time
    pending = patch(client, done, completed=False)
    assert pending["completed_date"] is pending["completed_at"] is None
    again = patch(client, pending, completed=True)
    assert again["completed_at"] == second_time and again["completed_date"] == date.today().isoformat()


def test_week_sorts_only_timed_tasks_by_linked_date(client):
    first = create(client, "week", linked_date="2027-01-02")
    second = create(client, "week")
    third = create(client, "week", linked_date=DAY)
    later = create(client, "week", linked_date=DAY, scheduled_time="08:00")
    earlier = create(client, "week", linked_date="2026-12-31", scheduled_time="18:00")
    params = {"scope": "week", "period_key": PERIODS["week"]}
    assert client.get(URL, params=params).json()["tasks"] == [earlier, later, first, second, third]


def set_local_time(monkeypatch, value):
    clock = Mock()
    clock.now.return_value.astimezone.return_value = datetime.fromisoformat(value)
    monkeypatch.setattr(home_tasks, "datetime", clock)


def test_deadlines_are_global_and_paginated_with_independent_totals(client, monkeypatch):
    now = "2027-01-01T09:45:59+08:00"
    set_local_time(monkeypatch, now)
    previous = "2026-12-31"
    old = create(client, "year", period_key="2025", deadline_date="2026-02-28")
    yesterday = create(client, "month", deadline_date=previous)
    last_minute = create(client, "year", deadline_date=previous, deadline_time="23:59")
    noon = create(client, "week", deadline_date=previous, deadline_time="12:00")
    late = create(client, deadline_date=DAY, deadline_time="09:44")
    current = create(client, "week", deadline_date=DAY, deadline_time="09:45")
    next_minute = create(client, deadline_date=DAY, deadline_time="09:46")
    all_day = create(client, "month", deadline_date=DAY)
    future = create(client, "year", deadline_date="2028-02-29")
    create(client)
    create(client, "week", deadline_date=previous, completed=True)
    create(client, "year", deadline_date="2028-01-01", completed=True)
    overdue = [late, *sorted([yesterday, last_minute], key=lambda row: row["id"]), noon, old]
    upcoming = [current, next_minute, all_day, future]
    params = {
        "scope": "day", "period_key": "2028-02-29", "date": "2027-03-25", "month": "2027-04",
        "include_completed": False,
    }
    assert "deadline_reminders" not in client.get(URL).json()
    assert "deadline_reminders" not in client.get(URL, params={"deadline_limit": 0, "deadline_offset": 2}).json()
    for limit, offset in [(50, 0), (2, 1), (2, 4), (1, 2**63)]:
        data = client.get(URL, params={**params, "deadline_limit": limit, "deadline_offset": offset}).json()
        assert data["tasks"] == data["date_activity"] == [] and data["calendar_days"] == {}
        assert data["deadline_reminders"] == {
            "as_of": now,
            "overdue": {"total": len(overdue), "items": overdue[offset:offset + limit]},
            "upcoming": {"total": len(upcoming), "items": upcoming[offset:offset + limit]},
        }
    for invalid in ({"deadline_limit": -1}, {"deadline_limit": 51}, {"deadline_limit": "1.5"}, {"deadline_offset": -1}):
        assert client.get(URL, params=invalid).status_code == 422


def test_all_day_deadlines_expire_only_at_local_midnight(client, monkeypatch):
    all_day = create(client, deadline_date=DAY)
    at_end = create(client, deadline_date=DAY, deadline_time="23:59")
    tomorrow = create(client, deadline_date="2027-01-02", deadline_time="00:00")
    tied = sorted([all_day, at_end], key=lambda row: row["id"])
    set_local_time(monkeypatch, "2027-01-01T23:59:59+08:00")
    before = client.get(URL, params={"deadline_limit": 5}).json()["deadline_reminders"]
    assert before["overdue"] == {"total": 0, "items": []}
    assert before["upcoming"]["items"] == [*tied, tomorrow]
    set_local_time(monkeypatch, "2027-01-02T00:00:00+08:00")
    after = client.get(URL, params={"deadline_limit": 5}).json()["deadline_reminders"]
    assert after["overdue"] == {"total": 2, "items": tied}
    assert after["upcoming"] == {"total": 1, "items": [tomorrow]}


def test_schedule_and_deadline_calendar_and_distinct_activity(client):
    next_day = "2027-01-02"
    morning = create(client, "year", linked_date=DAY, scheduled_time="08:15", deadline_date=DAY)
    daytime = create(client, **TIMING)
    pending = create(client)
    due = create(client, "month", deadline_date=DAY)
    due_next = create(client, "week", deadline_date=next_day)
    also_due = create(client, "year", period_key="2026", deadline_date=next_day)
    done = create(client, scheduled_time="07:30", deadline_date=DAY, completed=True, completed_date=DAY)
    create(client, "week", completed=True, completed_date="2026-12-31", deadline_date=next_day)

    data = client.get(URL, params={**DAILY, "date": DAY, "include_completed": False}).json()
    assert data["tasks"] == [daytime, pending]
    assert data["calendar_days"] == {
        DAY: {"total": 4, "completed": 1, "pending": 3, "completed_on_day": 1,
              "scopes": ["day", "month", "year"], "scheduled_pending": 2, "deadline_pending": 3},
        next_day: {"total": 0, "completed": 0, "pending": 0, "completed_on_day": 0,
                   "scopes": ["week", "year"], "deadline_pending": 2},
    }
    assert data["date_activity"] == [morning, daytime, pending, due, done]
    assert client.get(URL, params={"date": next_day}).json()["date_activity"] == [due_next, also_due]
    patch(client, morning, completed=True, completed_date=DAY)
    patch(client, daytime, completed=True, completed_date=DAY)
    calendar = client.get(URL, params={"date": DAY}).json()["calendar_days"]
    assert "scheduled_pending" not in calendar[DAY]
    assert calendar[DAY]["deadline_pending"] == 1


def restore(client, token, expected):
    response = client.post(URL, json={"restore_token": token})
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True, "restored_count": len(expected), "tasks": expected, "task": expected[0]}
    assert_error(client.post(URL, json={"restore_token": token}), 410, "HOME_TASK_UNDO_EXPIRED")


def test_delete_restores_original_row_only_from_an_exclusive_token(client, monkeypatch):
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-01T02:00:00Z")
    task = create(client, **TIMING, completed=True, completed_date=DAY)
    monkeypatch.setattr(home_tasks, "utc_now_text", lambda: "2027-01-02T03:45:00Z")
    edited = patch(client, task, sort_order=91, note_md="保留原备注")
    path = f"{URL}/{task['id']}"
    deleted = client.delete(path, params={"with_undo": 1})
    assert deleted.status_code == 200
    token = deleted.json()["undo_token"]
    assert isinstance(token, str) and token
    assert deleted.json() == {"ok": True, "task": edited, "deleted_id": task["id"], "undo_token": token}
    for invalid in (None, 123, False, [], "", "  "):
        assert client.post(URL, json={"restore_token": invalid}).status_code == 422
    for extra in ({"completed_at": edited["completed_at"]}, {"scope": "day"}, SINGLE):
        assert client.post(URL, json={"restore_token": token, **extra}).status_code == 422
    assert_error(client.post(URL, json={"restore_token": "unknown"}), 410, "HOME_TASK_UNDO_EXPIRED")
    assert client.get(URL).json()["tasks"] == []
    restore(client, token, [edited])
    assert client.get(URL).json()["tasks"] == [edited]
    assert client.delete(path, params={"with_undo": False}).json() == {
        "ok": True, "task": edited, "deleted_id": task["id"],
    }


def test_clear_completed_restores_only_deleted_rows_in_original_order(client):
    pending = create(client, **TIMING)
    first = create(client, **TIMING, completed=True, completed_date=DAY)
    second = patch(client, create(client, completed=True, completed_date="2027-01-03"), sort_order=8)
    week = create(client, "week", linked_date=DAY, **TIMING, completed=True)
    before = client.get(URL, params={"date": DAY}).json()
    cleared = client.post(CLEAR, params={"with_undo": True}, json=DAILY).json()
    token = cleared["undo_token"]
    assert cleared == {"ok": True, "deleted_count": 2, "deleted_tasks": [first, second], "undo_token": token}
    assert client.post(CLEAR, params={"with_undo": 1}, json=DAILY).json() == {
        "ok": True, "deleted_count": 0, "deleted_tasks": [],
    }
    assert {row["id"] for row in client.get(URL).json()["tasks"]} == {pending["id"], week["id"]}
    restore(client, token, [first, second])
    assert client.get(URL, params={"date": DAY}).json() == before


@pytest.mark.parametrize("conflict", ["id", "source"])
def test_restore_conflict_preserves_entire_batch_and_can_retry(client, monkeypatch, conflict):
    source = {"source_kind": "tax_calendar", "source_ref": "test-deadline"}
    first = create(client, completed=True, completed_date=DAY)
    last = create(client, **source, **TIMING, completed=True, completed_date=DAY)
    token = client.post(CLEAR, params={"with_undo": 1}, json=DAILY).json()["undo_token"]
    if conflict == "id":
        with monkeypatch.context() as scoped:
            scoped.setattr(home_tasks.secrets, "token_hex", lambda size: last["id"][3:])
            replacement = create(client, "week", content_md="同一标识的新任务")
    else:
        replacement = create(client, **source, content_md="同一来源的新任务")
    assert_error(client.post(URL, json={"restore_token": token}), 409, "HOME_TASK_UNDO_CONFLICT")
    assert client.get(URL).json()["tasks"] == [replacement]
    assert client.delete(f"{URL}/{replacement['id']}").status_code == 200
    create(client, "week", **source)
    create(client, period_key="2027-01-02", **source)
    restore(client, token, [first, last])
    assert client.get(URL, params=DAILY).json()["tasks"] == [last, first]


def test_undo_cache_bound_and_exact_expiry(client, monkeypatch):
    clock = Mock()
    clock.monotonic.return_value = 100.0
    monkeypatch.setattr(home_tasks, "time", clock)
    service = client.app.state.home_tasks
    removed = []
    for _ in range(65):
        task = service.create(SINGLE)["task"]
        token = service.delete(task["id"], with_undo=True)["undo_token"]
        removed.append((token, task))
    assert_error(client.post(URL, json={"restore_token": removed[0][0]}), 410, "HOME_TASK_UNDO_EXPIRED")
    clock.monotonic.return_value = 399.999
    token, item = removed[1]
    restore(client, token, [item])
    clock.monotonic.return_value = 400.0
    assert_error(client.post(URL, json={"restore_token": removed[-1][0]}), 410, "HOME_TASK_UNDO_EXPIRED")
    assert client.get(URL).json()["tasks"] == [item]


def test_restore_rolls_back_on_second_insert_and_keeps_token(tmp_path):
    with closing(HomeTaskService(tmp_path / "tasks.sqlite3")) as service:
        original = service.create({**DAILY, **TIMING, "markdown": "- [x] 甲\n- [x] 乙"})["tasks"]
        deleted = service.clear_completed(DAILY, with_undo=True)
        request = {"restore_token": deleted["undo_token"]}
        db = service._connection
        db.execute("""
            CREATE TEMP TRIGGER fail_second_insert BEFORE INSERT ON home_tasks
            WHEN NEW.content_md = '乙' BEGIN SELECT RAISE(ABORT, 'second insert failed'); END
        """)
        with pytest.raises(sqlite3.IntegrityError, match="second insert failed"):
            service.create(request)
        assert service.list_tasks()["tasks"] == []
        db.execute("DROP TRIGGER fail_second_insert")
        assert service.create(request)["tasks"] == original
        assert service.list_tasks()["tasks"] == original


def test_concurrent_restore_has_one_consumer_and_is_instance_local(tmp_path):
    path = tmp_path / "tasks.sqlite3"
    with closing(HomeTaskService(path)) as service, closing(HomeTaskService(path)) as other:
        original = service.create({**SINGLE, **TIMING})["task"]
        deleted = service.delete(original["id"], with_undo=True)
        request = {"restore_token": deleted["undo_token"]}
        with pytest.raises(home_tasks.HomeTaskError) as exc:
            other.create(request)
        assert exc.value.status_code == 410
        together = Barrier(2, timeout=5)

        def attempt():
            together.wait()
            try:
                return service.create(request)["restored_count"]
            except home_tasks.HomeTaskError as error:
                return error.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(attempt) for _ in range(2)]
            assert sorted(future.result() for future in attempts) == [1, 410]
        assert other.list_tasks()["tasks"] == [original]
