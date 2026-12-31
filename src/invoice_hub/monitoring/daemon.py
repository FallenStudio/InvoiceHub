from __future__ import annotations

import argparse
import queue
import signal
import sys
import time
from pathlib import Path

from invoice_hub.domain.models import utc_now_text
from invoice_hub.monitoring.state import MonitorState
from invoice_hub.monitoring.sync import MonitorSynchronizer
from invoice_hub.storage import SQLiteRepository
from invoice_hub.targets import ensure_runtime_layout, load_config, target_profile_for
from invoice_hub.targets.companies import company_outbound_for, company_taxpayer_for


def _event_kind(path: Path, state: MonitorState) -> str | None:
    if path.name.startswith("~$"):
        return None
    if state.supported_path(path):
        return "source"
    try:
        if path.resolve() == state.summary_xlsx.resolve():
            return "manual_edit"
    except OSError:
        if str(path) == str(state.summary_xlsx):
            return "manual_edit"
    return None


def _wait_for_stable_paths(paths: list[str], *, max_wait: float = 3.0, poll: float = 0.25) -> None:
    """Wait briefly for newly created/written source files to stop changing size/mtime."""
    targets = [Path(raw) for raw in paths if raw]
    if not targets:
        return
    deadline = time.monotonic() + max_wait
    previous: dict[str, tuple[int, int]] = {}
    while time.monotonic() < deadline:
        current: dict[str, tuple[int, int]] = {}
        for path in targets:
            try:
                stat = path.stat()
            except OSError:
                continue
            current[str(path)] = (int(stat.st_size), int(stat.st_mtime_ns))
        if not current:
            return
        if previous and current == previous:
            return
        previous = current
        time.sleep(poll)


def _update_daemon_status(state: MonitorState, **updates) -> dict:
    """Keep each daemon status read/modify/write inside the profile lock."""
    with state.sync_write_lock():
        return state.update_status(**updates)


def run_monitor(root_dir: Path, config_path: str | None, sync_interval_seconds: int = 60, once: bool = False, notify_self_test: bool = False) -> int:
    config = load_config(root_dir, config_path)
    layout, _notes = ensure_runtime_layout(config)
    profile = target_profile_for(config)
    state = MonitorState(profile, layout.db_path, sync_interval_seconds=sync_interval_seconds)
    repo = SQLiteRepository(layout.db_path)
    # Looked up on every sync: a long-running daemon must follow registry edits and month changes.
    synchronizer = MonitorSynchronizer(
        state,
        repo=repo,
        reference_markup_rate=config.reference_markup_rate,
        company_taxpayer=lambda: company_taxpayer_for(config, Path(profile.watch_dir)),
        company_outbound=lambda: company_outbound_for(config, Path(profile.watch_dir)),
    )

    if notify_self_test:
        state.notify_self_test()
        return 0

    if not state.acquire_lock():
        return 2
    state.clear_stop_flag()
    stop_requested = False

    def request_stop(_signum=None, _frame=None) -> None:
        nonlocal stop_requested
        stop_requested = True
        state.request_stop()

    signal.signal(signal.SIGTERM, request_stop)
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, request_stop)

    event_queue: queue.Queue[tuple[str, str]] = queue.Queue()
    observer = None
    try:
        _update_daemon_status(
            state,
            status="running",
            pid=state.lock_pid(),
            started_at=state.read_lock().get("started_at"),
            last_error="",
            ready=False,
            observer_active=False,
        )
        repo.append_event("monitor.started", {"target_id": profile.id, "pid": state.lock_pid(), "watch_dir": str(state.watch_dir)})
        state.log_event("MONITOR_STARTED", f"pid={state.lock_pid()} watch_dir={state.watch_dir} interval={sync_interval_seconds}")
        synchronizer.run_sync("startup_sync", force=False)
        if once:
            return 0

        observer_active = False
        try:
            if sys.platform == "darwin":
                from invoice_hub.monitoring.polling_observer import (
                    PollingObserver as Observer,
                )

                observer_name = "polling"

                class FileSystemEventHandler:
                    pass
            else:
                try:
                    from watchdog.events import FileSystemEventHandler
                    from watchdog.observers import Observer

                    observer_name = "native"
                except ImportError:
                    from invoice_hub.monitoring.polling_observer import (
                        PollingObserver as Observer,
                    )

                    observer_name = "polling_fallback"

                    class FileSystemEventHandler:
                        pass

            class Handler(FileSystemEventHandler):
                def on_any_event(self, event):  # type: ignore[no-untyped-def]
                    if getattr(event, "is_directory", False):
                        return
                    candidates = [getattr(event, "src_path", ""), getattr(event, "dest_path", "")]
                    for raw in candidates:
                        if not raw:
                            continue
                        path = Path(raw)
                        kind = _event_kind(path, state)
                        if kind:
                            # Keep observer callbacks lock-free so sync_write_lock contention never blocks filesystem events.
                            event_queue.put((kind, str(path)))

            observer = Observer()
            observer.schedule(Handler(), str(state.watch_dir), recursive=True)
            observer.schedule(Handler(), str(state.workspace_dir), recursive=False)
            observer.start()
            observer_active = True
            state.log_event("WATCHDOG_STARTED", f"observer={observer_name} watch_dir and workspace observers active")
        except Exception as exc:
            state.log_event("WATCHDOG_UNAVAILABLE", f"falling back to periodic scan: {exc}", level="WARN")

        # Close the gap between the first scan and observer/fallback initialization.
        synchronizer.run_sync("startup_sync", force=False)
        _update_daemon_status(state, ready=True, observer_active=observer_active, ready_at=utc_now_text())
        state.log_event("MONITOR_READY", f"observer_active={observer_active}")

        next_periodic = time.time() + max(5, int(sync_interval_seconds))
        next_heartbeat = time.time() + 30
        retry_delays = (2.0, 4.0, 8.0)
        pending_retry_at: float | None = None
        retry_attempt = 0
        while not stop_requested and not state.stop_requested():
            drained: list[tuple[str, str]] = []
            try:
                drained.append(event_queue.get(timeout=0.5))
                time.sleep(1.0)
                while True:
                    drained.append(event_queue.get_nowait())
            except queue.Empty:
                pass
            if drained:
                kinds = {kind for kind, _path in drained}
                paths = sorted({path for _kind, path in drained})
                last_kind, last_path = drained[-1]
                _update_daemon_status(state, last_event_at=utc_now_text(), last_event_path=last_path, last_event_kind=last_kind)
                _wait_for_stable_paths(paths)
                trigger = "manual_edit" if kinds == {"manual_edit"} else "event_sync"
                sync_result = synchronizer.run_sync(trigger, force=False, event_paths=paths)
                if sync_result.get("ok"):
                    pending_retry_at = None
                    retry_attempt = 0
                elif retry_attempt < len(retry_delays):
                    pending_retry_at = time.monotonic() + retry_delays[retry_attempt]
                    retry_attempt += 1
                else:
                    pending_retry_at = None
            elif pending_retry_at is not None and time.monotonic() >= pending_retry_at:
                sync_result = synchronizer.run_sync("event_sync", force=False)
                if sync_result.get("ok"):
                    pending_retry_at = None
                    retry_attempt = 0
                elif retry_attempt < len(retry_delays):
                    pending_retry_at = time.monotonic() + retry_delays[retry_attempt]
                    retry_attempt += 1
                else:
                    pending_retry_at = None
            now = time.time()
            if now >= next_periodic:
                sync_result = synchronizer.run_sync("periodic_sync", force=False)
                if sync_result.get("ok"):
                    pending_retry_at = None
                    retry_attempt = 0
                next_periodic = now + max(5, int(sync_interval_seconds))
            if now >= next_heartbeat:
                repo.append_event("monitor.heartbeat", {"target_id": profile.id, "pid": state.lock_pid()})
                _update_daemon_status(state, status="running", last_heartbeat_at=utc_now_text())
                next_heartbeat = now + 30
        state.log_event("MONITOR_STOPPING", "stop flag detected")
        return 0
    finally:
        if observer is not None:
            try:
                observer.stop()
                observer.join(timeout=5)
            except Exception:
                pass
        _update_daemon_status(state, status="stopped", ready=False, observer_active=False, stopped_at=utc_now_text())
        repo.append_event("monitor.stopped", {"target_id": profile.id, "pid": state.lock_pid()})
        state.log_event("MONITOR_STOPPED", f"pid={state.lock_pid()}")
        state.release_lock()
        state.clear_stop_flag()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Invoice Hub monitor daemon")
    parser.add_argument("--root", default=str(Path.cwd()))
    parser.add_argument("--config", default="")
    parser.add_argument("--sync-interval-seconds", type=int, default=60)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--notify-self-test", action="store_true")
    args = parser.parse_args(argv)
    return run_monitor(
        Path(args.root),
        args.config or None,
        sync_interval_seconds=args.sync_interval_seconds,
        once=args.once,
        notify_self_test=args.notify_self_test,
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
