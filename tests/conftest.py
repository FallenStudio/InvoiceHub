"""Session guard: the suite must never write the checkout's own runtime state.

The repository default config points at ./发票文件 and ./runtime. If a test (or an
import side effect, see ENG-07) builds an AppState from that config, the startup sync
rewrites those projections; with a local config pointing at a real directory it would
sync real invoices. This guard fails the run when any guarded file changes.
Set INVOICE_HUB_SKIP_REPO_STATE_GUARD=1 only while a live server runs from this checkout.
"""

import faulthandler
import multiprocessing
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUARDED_DIRECTORIES = ("runtime", "发票文件", "config")
WATCHDOG_TIMEOUT_ENV = "INVOICE_HUB_PYTEST_TEST_TIMEOUT_SECONDS"
WATCHDOG_SESSION_TIMEOUT_ENV = "INVOICE_HUB_PYTEST_SESSION_TIMEOUT_SECONDS"
WATCHDOG_SHUTDOWN_TIMEOUT_ENV = "INVOICE_HUB_PYTEST_SHUTDOWN_TIMEOUT_SECONDS"
_SLOW_TEST_OVERRIDES = {
    # Creating 10,000 XML files under Windows NTFS + Defender realtime scan takes ~13-14 min.
    "test_ten_thousand_files_only_parse_five_changes": 1200.0,
}


def _env_positive_float(name: str, default: float | None = None) -> float | None:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _watchdog_limit(nodeid: str) -> float | None:
    base = _env_positive_float(WATCHDOG_TIMEOUT_ENV)
    if base is None:
        return None
    for marker, override in _SLOW_TEST_OVERRIDES.items():
        if marker in nodeid:
            return max(base, override)
    return base


def _watchdog_runtime_summary() -> str:
    main_ident = threading.main_thread().ident
    threads = [
        f"{t.name}(daemon={t.daemon})"
        for t in threading.enumerate()
        if t.ident != main_ident
    ]
    children = [
        f"{p.name}(pid={p.pid},daemon={p.daemon})"
        for p in multiprocessing.active_children()
    ]
    return f"non_main_threads={threads} active_children={children}"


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
    test_limit = _env_positive_float(WATCHDOG_TIMEOUT_ENV)
    session_limit = _env_positive_float(WATCHDOG_SESSION_TIMEOUT_ENV)
    if test_limit is not None or session_limit is not None:
        raw_stderr = sys.__stderr__ or sys.stderr
        try:
            # Duplicate fd 2 before pytest's --capture=fd redirects fd 2 to a temp file,
            # so a C-level faulthandler exit still flushes the hanging nodeid & stacks.
            dup_fd = os.dup(raw_stderr.fileno())
            stream = os.fdopen(dup_fd, "w", encoding="utf-8", errors="replace", buffering=1)
        except OSError:
            stream = raw_stderr
        session.config.stash[_WATCHDOG_STREAM_KEY] = stream
        session.config.stash[_SESSION_START_KEY] = time.monotonic()
        if session_limit is not None:
            def _abort_session() -> None:
                nodeid = session.config.stash.get(_CURRENT_NODEID_KEY, "<session>")
                stream.write(
                    f"\n[pytest-watchdog] SESSION TIMEOUT (>{session_limit:.0f}s) at {nodeid}\n"
                    f"[pytest-watchdog] {_watchdog_runtime_summary()}\n"
                )
                stream.flush()
                faulthandler.dump_traceback(file=stream, all_threads=True)
                stream.flush()
                os._exit(2)

            session_timer = threading.Timer(session_limit, _abort_session)
            session_timer.daemon = True
            session_timer.start()
            session.config.stash[_SESSION_TIMER_KEY] = session_timer


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    limit = _watchdog_limit(item.nodeid)
    stream = item.session.config.stash.get(_WATCHDOG_STREAM_KEY, None)
    if limit is None and stream is None:
        yield
        return
    stream = stream or sys.__stderr__ or sys.stderr
    item.session.config.stash[_CURRENT_NODEID_KEY] = item.nodeid
    current_file = item.nodeid.split("::", 1)[0]
    prev_file = item.session.config.stash.get(_LAST_FILE_KEY, "")
    if prev_file != current_file:
        now = time.monotonic()
        if prev_file:
            prev_start = item.session.config.stash.get(_LAST_FILE_START_KEY, now)
            stream.write(f"\n[pytest-watchdog] done: {prev_file} ({now - prev_start:.1f}s)\n")
        item.session.config.stash[_LAST_FILE_KEY] = current_file
        item.session.config.stash[_LAST_FILE_START_KEY] = now
        stream.write(f"\n[pytest-watchdog] file: {current_file}\n")
        stream.flush()

    if limit is None:
        yield
        return

    warn_delay = max(1.0, limit - 5.0)

    def _warn_before_abort() -> None:
        stream.write(
            f"\n[pytest-watchdog] HUNG TEST (>{warn_delay:.0f}s): {item.nodeid}\n"
            f"[pytest-watchdog] {_watchdog_runtime_summary()}\n"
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
    session_timer = session.config.stash.get(_SESSION_TIMER_KEY, None)
    if session_timer is not None:
        session_timer.cancel()
    stream = session.config.stash.get(_WATCHDOG_STREAM_KEY, None)
    if stream is not None:
        now = time.monotonic()
        last_file = session.config.stash.get(_LAST_FILE_KEY, "")
        if last_file:
            last_start = session.config.stash.get(_LAST_FILE_START_KEY, now)
            stream.write(f"\n[pytest-watchdog] done: {last_file} ({now - last_start:.1f}s)\n")
        total = now - session.config.stash.get(_SESSION_START_KEY, now)
        stream.write(
            f"\n[pytest-watchdog] sessionfinish exitstatus={session.exitstatus} total={total:.1f}s "
            f"{_watchdog_runtime_summary()}\n"
        )
        stream.flush()
        # Keep the duplicated stderr open and guard interpreter shutdown (threading._shutdown /
        # multiprocessing._cleanup) so a leaked non-daemon thread/process dumps stacks & exits.
        shutdown_limit = _env_positive_float(WATCHDOG_SHUTDOWN_TIMEOUT_ENV, default=30.0)
        if shutdown_limit is not None:
            faulthandler.dump_traceback_later(shutdown_limit, repeat=False, file=stream, exit=True)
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
_LAST_FILE_START_KEY = pytest.StashKey[float]()
_CURRENT_NODEID_KEY = pytest.StashKey[str]()
_SESSION_START_KEY = pytest.StashKey[float]()
_SESSION_TIMER_KEY = pytest.StashKey[threading.Timer]()
_WATCHDOG_STREAM_KEY = pytest.StashKey[object]()
