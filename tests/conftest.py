"""Session guard: the suite must never write the checkout's own runtime state.

The repository default config points at ./发票文件 and ./runtime. If a test (or an
import side effect, see ENG-07) builds an AppState from that config, the startup sync
rewrites those projections; with a local config pointing at a real directory it would
sync real invoices. This guard fails the run when any guarded file changes.
Set INVOICE_HUB_SKIP_REPO_STATE_GUARD=1 only while a live server runs from this checkout.
"""

import faulthandler
import os
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUARDED_DIRECTORIES = ("runtime", "发票文件", "config")
WATCHDOG_TIMEOUT_ENV = "INVOICE_HUB_PYTEST_TEST_TIMEOUT_SECONDS"
_SLOW_TEST_OVERRIDES = {
    # Creating 10,000 XML files under Windows NTFS + Defender realtime scan takes ~13-14 min.
    "test_ten_thousand_files_only_parse_five_changes": 1200.0,
}


def _watchdog_limit(nodeid: str) -> float | None:
    raw = (os.environ.get(WATCHDOG_TIMEOUT_ENV) or "").strip()
    if not raw:
        return None
    try:
        base = float(raw)
    except ValueError:
        return None
    if base <= 0:
        return None
    for marker, override in _SLOW_TEST_OVERRIDES.items():
        if marker in nodeid:
            return max(base, override)
    return base


def _repo_state_snapshot() -> dict[str, tuple[int, int]]:
    files: dict[str, tuple[int, int]] = {}
    for name in GUARDED_DIRECTORIES:
        base = ROOT / name
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file():
                stat = path.stat()
                files[path.relative_to(ROOT).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return files


def pytest_sessionstart(session: pytest.Session) -> None:
    session.config.stash[_SNAPSHOT_KEY] = _repo_state_snapshot()
    if (os.environ.get(WATCHDOG_TIMEOUT_ENV) or "").strip():
        raw_stderr = sys.__stderr__ or sys.stderr
        try:
            # Duplicate fd 2 before pytest's --capture=fd redirects fd 2 to a temp file,
            # so a C-level faulthandler exit still flushes the hanging nodeid & stacks.
            dup_fd = os.dup(raw_stderr.fileno())
            session.config.stash[_WATCHDOG_STREAM_KEY] = os.fdopen(dup_fd, "w", encoding="utf-8", errors="replace", buffering=1)
        except OSError:
            session.config.stash[_WATCHDOG_STREAM_KEY] = raw_stderr


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    limit = _watchdog_limit(item.nodeid)
    if limit is None:
        yield
        return
    stream = item.session.config.stash.get(_WATCHDOG_STREAM_KEY, None) or sys.__stderr__ or sys.stderr
    current_file = item.nodeid.split("::", 1)[0]
    if item.session.config.stash.get(_LAST_FILE_KEY, "") != current_file:
        item.session.config.stash[_LAST_FILE_KEY] = current_file
        stream.write(f"\n[pytest-watchdog] file: {current_file}\n")
        stream.flush()

    warn_delay = max(1.0, limit - 5.0)

    def _warn_before_abort() -> None:
        stream.write(
            f"\n[pytest-watchdog] HUNG TEST (>{warn_delay:.0f}s): {item.nodeid}\n"
        )
        stream.flush()
        faulthandler.dump_traceback(file=stream, all_threads=True)
        stream.flush()

    timer = threading.Timer(warn_delay, _warn_before_abort)
    timer.daemon = True
    timer.start()
    faulthandler.dump_traceback_later(limit, repeat=False, file=stream, exit=True)
    try:
        yield
    finally:
        timer.cancel()
        faulthandler.cancel_dump_traceback_later()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    stream = session.config.stash.get(_WATCHDOG_STREAM_KEY, None)
    if stream is not None and stream not in (sys.stderr, sys.__stderr__):
        try:
            stream.close()
        except OSError:
            pass
    before = session.config.stash.get(_SNAPSHOT_KEY, None)
    if before is None or os.environ.get("INVOICE_HUB_SKIP_REPO_STATE_GUARD") == "1":
        return
    after = _repo_state_snapshot()
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    if not changed:
        return
    session.exitstatus = pytest.ExitCode.TESTS_FAILED
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_line(
            "Tests wrote the checkout's runtime state (use tmp_path-based config instead):",
            red=True,
        )
        for path in changed[:20]:
            reporter.write_line(f"  {path}", red=True)


_SNAPSHOT_KEY = pytest.StashKey[dict[str, tuple[int, int]]]()
_LAST_FILE_KEY = pytest.StashKey[str]()
_WATCHDOG_STREAM_KEY = pytest.StashKey[object]()
