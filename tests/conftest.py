"""Session guard: the suite must never write the checkout's own runtime state.

The repository default config points at ./发票文件 and ./runtime. If a test (or an
import side effect, see ENG-07) builds an AppState from that config, the startup sync
rewrites those projections; with a local config pointing at a real directory it would
sync real invoices. This guard fails the run when any guarded file changes.
Set INVOICE_HUB_SKIP_REPO_STATE_GUARD=1 only while a live server runs from this checkout.
"""

import ctypes
import faulthandler
import multiprocessing
import os
import subprocess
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
_WINDOWS_WATCHED_EXES = {
    "python.exe",
    "pythonw.exe",
    "python3.exe",
    "pwsh.exe",
    "powershell.exe",
    "cmd.exe",
    "node.exe",
    "java.exe",
    "javaw.exe",
}


def _win_snapshot_processes() -> dict[int, tuple[int, str]]:
    """Return {pid: (ppid, exe_lower)} on Windows via Toolhelp32 (<1ms, stdlib only)."""
    if os.name != "nt":
        return {}
    try:
        from ctypes import wintypes

        class _ProcessEntry32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        kernel32 = ctypes.windll.kernel32
        snap = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        if snap in (0, -1, ctypes.c_void_p(-1).value):
            return {}
        try:
            entry = _ProcessEntry32W()
            entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
            result: dict[int, tuple[int, str]] = {}
            if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                while True:
                    result[int(entry.th32ProcessID)] = (
                        int(entry.th32ParentProcessID),
                        str(entry.szExeFile).lower(),
                    )
                    if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                        break
            return result
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return {}


def _win_command_line(pid: int) -> str:
    if os.name != "nt":
        return ""
    try:
        res = subprocess.run(
            [
                "pwsh",
                "-NoLogo",
                "-NoProfile",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' -ErrorAction SilentlyContinue).CommandLine",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


def _win_reap_leaked_processes(
    stream,
    baseline_pids: set[int],
    context_label: str,
    *,
    kill: bool = True,
) -> list[str]:
    if os.name != "nt" or not baseline_pids:
        return []
    me = os.getpid()
    snap = _win_snapshot_processes()
    suspects: list[tuple[int, int, str]] = []
    for pid, (ppid, exe) in snap.items():
        if pid == me or pid in baseline_pids:
            continue
        if ppid == me or exe in _WINDOWS_WATCHED_EXES:
            suspects.append((pid, ppid, exe))
    if not suspects:
        return []
    # Give briefly exiting workers a 100ms grace beat before flagging as leaked.
    time.sleep(0.1)
    snap2 = _win_snapshot_processes()
    leaked: list[str] = []
    for pid, ppid, exe in suspects:
        if pid not in snap2:
            continue
        cmd = _win_command_line(pid)
        is_descendant = ppid == me
        looks_ours = any(
            marker in cmd.lower()
            for marker in ("invoice_hub", "invoicehub", "pytest", "multiprocessing", "temp")
        )
        if not (is_descendant or looks_ours):
            continue
        record = f"after={context_label} pid={pid} ppid={ppid} exe={exe} cmd={cmd[:240]}"
        leaked.append(record)
        stream.write(f"\n[pytest-watchdog] LEAKED PROCESS {record}\n")
        stream.flush()
        if kill:
            try:
                subprocess.run(
                    [
                        str(Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/taskkill.exe"),
                        "/PID",
                        str(pid),
                        "/T",
                        "/F",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    check=False,
                )
            except Exception:
                pass
    return leaked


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
        baseline_pids = set(_win_snapshot_processes().keys())
        session.config.stash[_WIN_BASELINE_PIDS_KEY] = baseline_pids
        session.config.stash[_LEAKED_PROCS_KEY] = []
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
                _win_reap_leaked_processes(stream, baseline_pids, f"session-timeout:{nodeid}")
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
    baseline_pids = item.session.config.stash.get(_WIN_BASELINE_PIDS_KEY, set())
    if prev_file != current_file:
        now = time.monotonic()
        if prev_file:
            prev_start = item.session.config.stash.get(_LAST_FILE_START_KEY, now)
            stream.write(f"\n[pytest-watchdog] done: {prev_file} ({now - prev_start:.1f}s)\n")
            leaked = _win_reap_leaked_processes(stream, baseline_pids, prev_file)
            if leaked:
                item.session.config.stash.setdefault(_LEAKED_PROCS_KEY, []).extend(leaked)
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
        _win_reap_leaked_processes(stream, baseline_pids, f"hung-test:{item.nodeid}")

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
        baseline_pids = session.config.stash.get(_WIN_BASELINE_PIDS_KEY, set())
        if last_file:
            last_start = session.config.stash.get(_LAST_FILE_START_KEY, now)
            stream.write(f"\n[pytest-watchdog] done: {last_file} ({now - last_start:.1f}s)\n")
            leaked = _win_reap_leaked_processes(stream, baseline_pids, last_file)
            if leaked:
                session.config.stash.setdefault(_LEAKED_PROCS_KEY, []).extend(leaked)
        all_leaked = session.config.stash.get(_LEAKED_PROCS_KEY, [])
        if all_leaked:
            stream.write(
                f"\n[pytest-watchdog] TOTAL LEAKED WINDOWS PROCESSES: {len(all_leaked)}\n"
                + "\n".join(f"  - {item}" for item in all_leaked)
                + "\n"
            )
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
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
_WIN_BASELINE_PIDS_KEY = pytest.StashKey[set[int]]()
_LEAKED_PROCS_KEY = pytest.StashKey[list[str]]()
