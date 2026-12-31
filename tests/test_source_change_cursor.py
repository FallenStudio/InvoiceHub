"""Exercise the real worker, manifest and readers with a local journal simulator."""
import json
import multiprocessing
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from invoice_hub.services.file_preview import FilePreviewService
from invoice_hub.services.sources import SourceService
from invoice_hub.storage.source_adapters import (
    ChangeCursor,
    ChangeCursorInvalid,
    ChangePage,
    SourceChange,
    SourceError,
)
from invoice_hub.storage.source_journal import replay
from test_monitoring import _sample_xml
from test_server_sources import wait


def _file(key, version, path=None, amount="1234.56"):
    body = _sample_xml().replace("1234.56", amount)
    return {"file_id": key, "relative": path or f"{key}.xml", "kind": "file",
            "size": len(body.encode()), "version": version, "body": body}


def _dir(key):
    return {"file_id": key, "relative": key, "kind": "directory", "size": 0, "version": "directory"}


class SyntheticCursorSource:
    strength = "synthetic_cursor_strong_version"

    def __init__(self, root):
        self.root = Path(root)
        self.root_identity = [self.read().get("root_identity", "synthetic-root")]

    def read(self):
        return json.loads((self.root / "feed.json").read_text(encoding="utf-8"))

    def write(self, state):
        (self.root / "feed.json").write_text(json.dumps(state), encoding="utf-8")

    def trace(self, *call):
        with (self.root / "trace.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(call) + "\n")

    def apply(self, *changes, state=None):
        state = self.read() if state is None else state
        for key, row in changes:
            state["sequence"] += 1
            state["events"].append([state["sequence"], key, row])
            if row is None:
                del state["rows"][key]
            else:
                state["rows"][key] = row
        self.write(state)

    @staticmethod
    def cursor(state, sequence):
        return ChangeCursor(f'private-token-{sequence}', state["journal"], state["scope"], sequence)

    def begin_baseline(self):
        self.trace("baseline")
        self.baseline = self.read()
        return self.cursor(self.baseline, self.baseline["sequence"])

    def entries(self, report):
        self.trace("entries")
        if self.baseline.get("deny_listing"):
            raise PermissionError("synthetic permission revoked")
        # Simulate a server event occurring during a consistent paginated listing.
        if during := self.baseline.get("during_listing"):
            state = self.read()
            state.pop("during_listing")
            self.apply(*during, state=state)
        return list(self.baseline["rows"].values())

    def changes(self, cursor, scope):
        assert scope == str(self.root)
        self.trace("changes", cursor.sequence)
        state = self.read()
        if cursor.sequence < state.get("retained_from", 0):
            raise ChangeCursorInvalid("cursor_expired")
        if cursor.scope_revision != state["scope"] and state.get("permission_changed"):
            raise ChangeCursorInvalid("permission_changed")
        remaining = [event for event in state["events"] if event[0] > cursor.sequence]
        if remaining and state.get("gap"):
            remaining = remaining[1:]
        # An invalid empty response that advanced its cursor must also fall back.
        terminal = remaining[1][0] if len(remaining) > 2 else state["sequence"]
        return ChangePage(tuple(SourceChange(*event) for event in remaining[:2]),
                          self.cursor(state, terminal), has_more=len(remaining) > 2)

    def copy(self, entry, output, report):
        self.trace("copy", entry["file_id"])
        state = self.read()
        row = state["rows"].get(entry["file_id"])
        if (not row or row["version"] != entry["version"] or row["relative"] != entry["relative"]
                or state.get("fail_copy") == entry["file_id"]):
            raise SourceError("合成来源版本冲突。", "source_changed")
        output.write_bytes(row["body"].encode())
        if during := state.pop("during_copy", None):
            self.apply(*during, state=state)

    def close(self):
        pass


def _synthetic_worker(pipe, profile, root, kind, data):
    # Spawn imports the production worker anew; only its adapter factory is replaced.
    from invoice_hub.services import source_worker

    connection = SyntheticCursorSource(profile["root"])
    source_worker.adapter = lambda _saved, _root: connection
    if connection.read().get("fail_projection"):
        from invoice_hub.projections import cost_analysis

        def fail(*_args, **_kwargs):
            raise OSError("synthetic cost output write failed")

        cost_analysis.build_cost_analysis_outputs = fail
    source_worker.worker(pipe, profile, root, kind, data)


def _service(root):
    return SourceService(root, previews=FilePreviewService(), worker_target=_synthetic_worker,
                         companies=SimpleNamespace(get_company=lambda _: {"revision": 1, "company": {
                             "name": "合成公司", "taxpayer_periods": [],
                         }}))


def _run(service, sid, kind="scan", **kwargs):
    service.start(sid, kind, **kwargs)
    result = wait(service, sid)
    assert result["connection"] == "online" and result["sync"] == "idle", result
    return result


def _trace(feed):
    path = feed.root / "trace.jsonl"
    calls = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.unlink()
    return calls


def _snapshot(service, sid):
    return json.loads((service.root / sid / "snapshot.json").read_text(encoding="utf-8"))


def _receipts(service, sid):
    with closing(sqlite3.connect(service.root / sid / "change-journal.sqlite3")) as db:
        return db.execute("SELECT source_id, journal_id, sequence FROM receipts ORDER BY sequence").fetchall()


def _bind(service, sid, scope=""):
    body = {"revision": 1, "binding": {"company_id": "synthetic-company", "role": "cost_invoice_dir",
                                     "scope_parent_id": scope}}
    plan = service.preview_settings(sid, body)
    service.configure(sid, {**body, "preview_hash": plan["preview_hash"], "confirm": True})


@pytest.fixture
def cursor_env(tmp_path):
    server = tmp_path / "server"
    server.mkdir()
    state = {"sequence": 0, "journal": "private-journal-a", "scope": "private-scope-a", "events": [],
             "rows": {"a": _file("a", "private-v1"), "same": _file("same", "private-v1"),
                      "drop": _file("drop", "private-v1"), "bucket": _dir("bucket")}}
    (server / "feed.json").write_text(json.dumps(state), encoding="utf-8")
    service = _service(tmp_path / "private")
    sid = service.add({"protocol": "mounted", "name": "合成", "root": str(server)})["id"]
    try:
        yield service, sid, SyntheticCursorSource(server)
    finally:
        service.close()


def test_first_listing_closes_gap_and_reconnect_only_updates_changed_files(cursor_env):
    service, sid, feed = cursor_env
    state = feed.read()
    state["during_listing"] = [["during-listing", _file("during-listing", "private-v1")]]
    feed.write(state)
    first = _run(service, sid)
    assert _snapshot(service, sid)["change_sync"] == {"mode": "baseline", "fallback_reason": "", "enumerated": 4,
                                    "changes": 1, "downloaded": 0, "parsed": 0}
    assert first["entry_count"] == 5
    assert _trace(feed) == [["baseline"], ["entries"], ["changes", 0]]
    assert "private-token" not in json.dumps(first)
    assert "private-v1" not in json.dumps(service.entries(sid))
    assert service.list()["capabilities"]["change_cursor"] is False
    _bind(service, sid)
    summary = _run(service, sid, "summary")
    assert _snapshot(service, sid)["change_sync"]["downloaded"] == 4
    assert service.company_bindings("synthetic-company")["cost_invoice_dir"].snapshot_state == "current"
    assert [call for call in _trace(feed) if call[0] == "entries"] == []

    service.cancel(sid, disconnect=True)
    steady = _run(service, sid)
    assert steady["generation"] == first["generation"] and steady["summary"] == summary["summary"]
    assert _trace(feed) == [["changes", 1]]
    original_rows = {row["name"]: row["id"] for row in service.entries(sid)["items"]}
    # Folding multiple writes reads only the last version. A move with the same
    # basename and unchanged content reuses its already verified local copy.
    revised = _file("a", "private-v3", amount="2234.56")
    feed.apply(("a", _file("a", "private-v2")), ("a", revised),
               ("drop", None), ("new", _file("new", "private-v1")),
               ("same", _file("same", "private-v1", "bucket/same.xml")))
    next_state = _run(service, sid)
    counts = _snapshot(service, sid)["change_sync"]
    assert counts == {"mode": "delta", "fallback_reason": "", "enumerated": 0,
                      "changes": 5, "downloaded": 2, "parsed": 4}
    assert _trace(feed) == [["changes", 1], ["changes", 3], ["changes", 5], ["copy", "a"], ["copy", "new"]]
    assert _receipts(service, sid) == [(sid, "private-journal-a", seq) for seq in range(1, 7)]
    latest = {row["relative"]: row["id"] for row in _snapshot(service, sid)["entries"] if row["kind"] == "file"}
    assert latest["bucket/same.xml"] == original_rows["same.xml"]
    assert "drop.xml" not in latest
    projected = service.summary(sid)
    assert not projected["stale"]
    assert {row["entry_id"] for row in projected["items"]} == set(latest.values())
    assert next(row for row in projected["items"] if row["relative"] == "a.xml")["amount"] == "2234.56"
    view = service.company_bindings("synthetic-company")["cost_invoice_dir"]
    assert view.snapshot_state == "current" and view.generation == next_state["summary"]


@pytest.mark.parametrize(("patch", "reason"), [
    ({"gap": True}, "journal_discontinuous"),
    ({"retained_from": 1}, "cursor_expired"),
    ({"journal": "private-journal-b"}, "journal_changed"),
    ({"scope": "private-scope-b"}, "scope_changed"),
])
def test_discontinuous_cursor_automatically_rebases(cursor_env, patch, reason):
    service, sid, feed = cursor_env
    first = _run(service, sid)
    _trace(feed)
    feed.apply(("a", None), ("new", _file("new", "private-v1")))
    state = feed.read()
    feed.write({**state, **patch})
    rebound = _run(service, sid)
    assert rebound["generation"] != first["generation"]
    counts = _snapshot(service, sid)["change_sync"]
    assert counts["mode"] == "baseline" and counts["fallback_reason"] == reason
    assert _trace(feed) == [["changes", 0], ["baseline"], ["entries"], ["changes", 2]]
    assert _snapshot(service, sid)["committed_cursor"]["sequence"] == 2
    assert {row["name"] for row in service.entries(sid)["items"]} == {"bucket", "new.xml", "same.xml", "drop.xml"}


def test_permissions_failure_keeps_complete_manifest_and_blocks_old_preview(cursor_env):
    service, sid, feed = cursor_env
    _run(service, sid)
    _bind(service, sid)
    _run(service, sid, "summary")
    active = _snapshot(service, sid)
    removed_id = next(row["id"] for row in active["entries"] if row["file_id"] == "drop")
    lease = service.preview(sid, removed_id)
    state = feed.read()
    # Narrower authorization changes the visible baseline, not the server's list of tombstones.
    state["rows"].pop("drop")
    feed.write({**state, "scope": "private-scope-b", "permission_changed": True, "deny_listing": True})
    _trace(feed)
    service.start(sid, "scan")
    failed = wait(service, sid)
    assert failed["snapshot"] == "unknown" and failed["error_code"] == "auth_required"
    assert _snapshot(service, sid) == active
    assert _trace(feed) == [["changes", 0], ["baseline"], ["entries"]]
    assert service.summary(sid)["stale"]
    assert service.company_bindings("synthetic-company")["cost_invoice_dir"].snapshot_state == "unknown"
    with pytest.raises(SourceError, match="授权"):
        service.preview_content(sid, lease["job_id"])
    service.close()

    restored = _service(service.root)
    try:
        with pytest.raises(SourceError, match="授权范围"):
            restored.preview(sid, removed_id, allow_stale=True)
        state = feed.read()
        state.pop("deny_listing")
        feed.write(state)
        _run(restored, sid)
        assert _snapshot(restored, sid)["change_sync"]["fallback_reason"] == "permission_changed"
        assert _trace(feed) == [["changes", 0], ["baseline"], ["entries"], ["changes", 0],
                                ["copy", "a"], ["copy", "same"]]
        assert removed_id not in {row["entry_id"] for row in restored.summary(sid)["items"]}
        assert restored.company_bindings("synthetic-company")["cost_invoice_dir"].snapshot_state == "current"
    finally:
        restored.close()


def test_copy_failure_and_later_event_leave_old_generation_replayable(cursor_env):
    service, sid, feed = cursor_env
    _run(service, sid)
    _run(service, sid, "summary")
    active = _snapshot(service, sid)
    _trace(feed)
    feed.apply(("a", _file("a", "private-v2", amount="2234.56")),
               ("new", _file("new", "private-v1")))
    feed.write({**feed.read(), "fail_copy": "new"})
    service.start(sid, "scan")
    assert wait(service, sid)["error_code"] == "source_changed"
    assert _snapshot(service, sid) == active and service.summary(sid)["stale"]
    assert _trace(feed) == [["changes", 0], ["copy", "a"], ["copy", "new"]]
    assert len(_receipts(service, sid)) == 2
    state = feed.read()
    state.pop("fail_copy")
    state["during_copy"] = [["drop", None]]
    feed.write(state)
    result = _run(service, sid)
    assert result["entry_count"] == 5
    assert _snapshot(service, sid)["committed_cursor"]["sequence"] == 2
    assert _trace(feed) == [["changes", 0], ["copy", "a"], ["copy", "new"]]
    assert len(_receipts(service, sid)) == 2
    later = _run(service, sid)
    assert later["entry_count"] == 4 and _snapshot(service, sid)["change_sync"]["changes"] == 1
    assert _trace(feed) == [["changes", 2]]
    assert _snapshot(service, sid)["committed_cursor"]["sequence"] == 3


def test_scope_refresh_reuses_files_and_publishes_all_active_views_together(cursor_env):
    service, sid, feed = cursor_env
    _run(service, sid)
    scope = next(row["id"] for row in service.entries(sid)["items"] if row["name"] == "bucket")
    _bind(service, sid, scope)
    _run(service, sid, "summary")
    _run(service, sid, "summary", parent_id=scope)
    _trace(feed)
    feed.apply(("same", _file("same", "private-v1", "bucket/same.xml")))
    synced = _run(service, sid)
    counts = _snapshot(service, sid)["change_sync"]
    assert counts["parsed"] == counts["downloaded"] == 0
    assert _trace(feed) == [["changes", 0]]
    root_view, scope_view = service.summary(sid), service.summary(sid, scope)
    assert root_view["source_generation"] == scope_view["source_generation"] == synced["generation"]
    assert scope_view["count"] == 1 and scope_view["items"][0]["relative"] == "bucket/same.xml"
    assert service.company_bindings("synthetic-company")["cost_invoice_dir"].generation == scope_view["generation"]
    feed.apply(("bucket", None), ("same", None))
    removed = _run(service, sid)
    assert removed["summarized_scopes"] == [""]
    assert service.company_bindings("synthetic-company")["cost_invoice_dir"].snapshot_state == "none"


def test_projection_write_failure_does_not_commit_receipted_events(cursor_env):
    service, sid, feed = cursor_env
    _run(service, sid)
    _run(service, sid, "summary")
    active = _snapshot(service, sid)
    feed.apply(("drop", None))
    feed.write({**feed.read(), "fail_projection": True})
    service.start(sid, "scan")
    assert wait(service, sid)["error_code"] == "projection_failed"
    assert _snapshot(service, sid) == active and service.summary(sid)["count"] == 3
    assert _receipts(service, sid) == [(sid, "private-journal-a", 1)]
    feed.write({**feed.read(), "fail_projection": False})
    _run(service, sid)
    assert service.summary(sid)["count"] == 2


def _interrupt_publish(root, sid, when):
    from invoice_hub.services import sources

    write = sources.atomic_write_json

    def stop(path, payload):
        target = path.name == "snapshot.json" and payload.get("committed_cursor", {}).get("sequence") == 1
        if target and when == "before":
            os._exit(91)
        write(path, payload)
        if target and when == "after":
            os._exit(92)

    sources.atomic_write_json = stop
    service = _service(root)
    service.start(sid, "scan")
    wait(service, sid)
    raise AssertionError("expected real process interruption")


@pytest.mark.parametrize(("when", "exitcode", "committed"), [("before", 91, 0), ("after", 92, 1)])
def test_process_interrupted_around_manifest_replace_replays_without_losing_changes(cursor_env, when, exitcode, committed):
    service, sid, feed = cursor_env
    _run(service, sid)
    original = _run(service, sid, "summary")
    service.close()
    _trace(feed)
    feed.apply(("a", None))
    process = multiprocessing.get_context("spawn").Process(target=_interrupt_publish, args=(service.root, sid, when))
    process.start()
    try:
        process.join(20)
        assert process.exitcode == exitcode
    finally:
        if process.is_alive():
            process.terminate()
            process.join(5)
        process.close()
    assert _snapshot(service, sid)["committed_cursor"]["sequence"] == committed
    assert _trace(feed) == [["changes", 0]]
    assert _receipts(service, sid) == [(sid, "private-journal-a", 1)]

    restored = _service(service.root)
    try:
        status, summary = restored.get(sid), restored.summary(sid)
        assert status["error_code"] == "interrupted" and summary["stale"]
        assert (status["summary"] != original["summary"]) == bool(committed)
        assert summary["count"] == 3 - committed
        assert summary["source_generation"] == status["generation"]
        feed.apply(("later", _file("later", "private-v1")))
        _run(restored, sid)
        assert _snapshot(restored, sid)["change_sync"]["enumerated"] == 0
        assert _trace(feed) == [["changes", committed], ["copy", "later"]]
        assert _receipts(restored, sid) == [(sid, "private-journal-a", 1), (sid, "private-journal-a", 2)]
        assert {row["relative"] for row in restored.summary(sid)["items"]} == {"drop.xml", "same.xml", "later.xml"}
    finally:
        restored.close()


def test_overlapping_pages_and_replays_are_idempotent_but_conflicting_receipts_fail(tmp_path, monkeypatch):
    monkeypatch.setattr("invoice_hub.storage.source_journal.MAX_RECEIPTS", 2)
    start = ChangeCursor("start", "j", "s", 0)
    one = ChangeCursor("one", "j", "s", 1)
    final = ChangeCursor("final", "j", "s", 3)
    first = SourceChange(1, "item", _file("item", "private-v1"))
    modify = SourceChange(2, "item", _file("item", "private-v2"))
    delete = SourceChange(3, "item", None)
    pages = {0: ChangePage((first,), one, has_more=True), 1: ChangePage((first, modify, delete), final)}
    connection = SimpleNamespace(changes=lambda cursor, _scope: pages[cursor.sequence])
    for _ in range(2):
        rows, terminal, count = replay(connection, tmp_path, "source", [], start, "scope", lambda _: None)
        assert rows == [] and terminal == final and count == 3
        with closing(sqlite3.connect(tmp_path / "change-journal.sqlite3")) as db:
            assert db.execute("SELECT sequence FROM receipts ORDER BY sequence").fetchall() == [(2,), (3,)]
    pages[1] = ChangePage((first, SourceChange(2, "item", _file("item", "forged-version")), delete), final)
    with pytest.raises(ChangeCursorInvalid) as exc:
        replay(connection, tmp_path, "source", [], start, "scope", lambda _: None)
    assert exc.value.code == "journal_conflict"


@pytest.mark.parametrize("page", [
    ChangePage((), ChangeCursor("skips-a-change", "j", "s", 1)),
    ChangePage((), ChangeCursor("empty-loop", "j", "s", 0), has_more=True),
    ChangePage((SourceChange(1, "item", None),), ChangeCursor("start", "j", "s", 1)),
    ChangePage((SourceChange(1, "item", _file("item", "v", "missing/item.xml")),), ChangeCursor("one", "j", "s", 1)),
])
def test_invalid_page_cannot_leave_a_receipt_or_complete_candidate(tmp_path, page):
    connection = SimpleNamespace(changes=lambda *_: page)
    with pytest.raises(ChangeCursorInvalid, match="无法可靠续接"):
        replay(connection, tmp_path, "source", [], ChangeCursor("start", "j", "s", 0), "scope", lambda _: None)
    assert not (tmp_path / "change-journal.sqlite3").exists()
