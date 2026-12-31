"""Validate and fold read-only source deltas; the receipt log never commits a cursor."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import stat
from contextlib import closing
from pathlib import Path

from invoice_hub.storage.source_adapters import (
    MAX_ENTRIES,
    ChangeCursor,
    ChangeCursorInvalid,
    ChangePage,
    SourceChange,
    SourceError,
    relative,
)

MAX_PAGE_EVENTS = 1000
MAX_PAGES = 128
MAX_CHANGES = 10_000
MAX_RECEIPTS = 2 * MAX_CHANGES
_MAX_INT = 2**63 - 1


def _opaque(value, limit=256):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _sequence(value):
    return type(value) is int and 0 <= value <= _MAX_INT


def checked_cursor(value) -> ChangeCursor:
    if (not isinstance(value, ChangeCursor) or not _sequence(value.sequence)
            or not _opaque(value.token, 2048) or not _opaque(value.journal_id) or not _opaque(value.scope_revision)):
        raise ChangeCursorInvalid()
    return value


def load_cursor(raw) -> ChangeCursor:
    try:
        return checked_cursor(ChangeCursor(**raw))
    except TypeError:
        raise ChangeCursorInvalid() from None


def _entry(raw) -> dict:
    if not isinstance(raw, dict):
        raise ChangeCursorInvalid()
    file_id, path = raw.get("file_id"), raw.get("relative")
    kind, size, version = raw.get("kind"), raw.get("size"), raw.get("version")
    if (not _opaque(file_id) or not isinstance(path, str) or len(path) > 2048 or path.count("/") > 64
            or kind not in ("file", "directory") or not _sequence(size)
            or (kind == "directory" and size != 0) or not _opaque(version, 512)):
        raise ChangeCursorInvalid()
    path = relative(path)
    return {"file_id": file_id, "relative": path, "name": path.rsplit("/", 1)[-1],
            "kind": kind, "size": size, "version": version}


def _check_tree(rows):
    if len(rows) > MAX_ENTRIES:
        raise ChangeCursorInvalid("journal_limit")
    by_path = {row["relative"]: row["kind"] for row in rows.values()}
    if len(by_path) != len(rows):
        raise ChangeCursorInvalid()
    for path in by_path:
        parent, slash, _ = path.rpartition("/")
        if slash and by_path.get(parent) != "directory":
            raise ChangeCursorInvalid()


def _write_receipts(root: Path, sid: str, journal_id: str, receipts: dict[int, str]) -> None:
    if not receipts:
        return
    path = root / "change-journal.sqlite3"
    for candidate in (path, path.with_name(path.name + "-journal")):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SourceError("本机变更日志路径无效，已保留上次完整结果。", "unsafe_path")
    # These bounded hashes deduplicate pre-publication replays, including across a
    # restart. Only the manifest is allowed to advance the synchronization point.
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS receipts (
            source_id TEXT, journal_id TEXT, sequence INTEGER, digest TEXT NOT NULL,
            PRIMARY KEY (source_id, journal_id, sequence)
        )""")
        db.execute("BEGIN IMMEDIATE")
        previous = dict(db.execute("SELECT sequence, digest FROM receipts WHERE source_id=? AND journal_id=?",
                                   (sid, journal_id)))
        if any(seq in previous and previous[seq] != digest for seq, digest in receipts.items()):
            raise ChangeCursorInvalid("journal_conflict")
        db.executemany("INSERT INTO receipts VALUES (?, ?, ?, ?)",
                       ((sid, journal_id, seq, digest) for seq, digest in receipts.items() if seq not in previous))
        db.execute("DELETE FROM receipts WHERE source_id=? AND journal_id<>?", (sid, journal_id))
        db.execute("""DELETE FROM receipts WHERE source_id=? AND journal_id=? AND sequence IN (
            SELECT sequence FROM receipts WHERE source_id=? AND journal_id=?
            ORDER BY sequence DESC LIMIT -1 OFFSET ?
        )""", (sid, journal_id, sid, journal_id, MAX_RECEIPTS))


def replay(connection, root, sid, entries, cursor, scope, report):
    """Return one checked complete candidate and its terminal cursor, without publishing either."""
    start = cursor = checked_cursor(cursor)
    indexed = {}
    if len(entries) > MAX_ENTRIES:
        raise ChangeCursorInvalid("journal_limit")
    for raw in entries:
        entry = _entry(raw)
        if entry["file_id"] in indexed:
            raise ChangeCursorInvalid()
        indexed[entry["file_id"]] = entry
    _check_tree(indexed)
    receipts: dict[int, str] = {}
    tokens = {cursor.token}
    sequence = cursor.sequence
    for _ in range(MAX_PAGES):
        page = connection.changes(cursor, scope)
        if (not isinstance(page, ChangePage) or not isinstance(page.events, tuple)
                or len(page.events) > MAX_PAGE_EVENTS or type(page.has_more) is not bool):
            raise ChangeCursorInvalid()
        end = checked_cursor(page.terminal_cursor)
        if end.journal_id != start.journal_id:
            raise ChangeCursorInvalid("journal_changed")
        if end.scope_revision != start.scope_revision:
            raise ChangeCursorInvalid("scope_changed")
        for change in page.events:
            if (not isinstance(change, SourceChange) or not _sequence(change.sequence)
                    or not _opaque(change.file_id) or change.sequence <= start.sequence):
                raise ChangeCursorInvalid()
            entry = None if change.entry is None else _entry(change.entry)
            if entry is not None and entry["file_id"] != change.file_id:
                raise ChangeCursorInvalid()
            digest = hashlib.sha256(json.dumps([change.file_id, entry], sort_keys=True).encode()).hexdigest()
            if change.sequence in receipts:
                if receipts[change.sequence] != digest:
                    raise ChangeCursorInvalid("journal_conflict")
                continue
            if change.sequence != sequence + 1:
                raise ChangeCursorInvalid()
            if len(receipts) >= MAX_CHANGES:
                raise ChangeCursorInvalid("journal_limit")
            sequence = change.sequence
            receipts[sequence] = digest
            if entry is None:
                indexed.pop(change.file_id, None)
            else:
                indexed[change.file_id] = entry
        if end.sequence != sequence or (end.sequence != cursor.sequence and end.token in tokens):
            raise ChangeCursorInvalid()
        report({"phase": "scanning", "changes": len(receipts)})
        if not page.has_more:
            _check_tree(indexed)
            _write_receipts(root, sid, end.journal_id, receipts)
            return list(indexed.values()), end, len(receipts)
        if end.sequence <= cursor.sequence:
            raise ChangeCursorInvalid()
        tokens.add(end.token)
        cursor = end
    raise ChangeCursorInvalid("journal_limit")
