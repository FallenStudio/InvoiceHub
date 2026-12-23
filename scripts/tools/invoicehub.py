"""Packaged CLI launcher; resolves its own core, never the caller's working directory."""
import os
import site
import sys
from pathlib import Path

_CORE = Path(__file__).resolve().parents[2]


def _restore_sibling_venv_site_packages(core: Path) -> None:
    """Restore sibling .venv site-packages when a host dereferences .venv/bin/python via realpath()."""
    # Some MCP hosts (e.g. WorkBuddy 5.13.1 harness) canonicalize stdio `command` with
    # fs.realpath(), turning `.venv/bin/python` into the base interpreter and skipping
    # pyvenv.cfg activation. Packaged releases have no sibling `.venv` and stay untouched.
    if sys.prefix != sys.base_prefix:
        return
    venv = core / ".venv"
    cfg = venv / "pyvenv.cfg"
    if venv.is_symlink() or cfg.is_symlink() or not cfg.is_file():
        return
    major, minor = sys.version_info.major, sys.version_info.minor
    if os.name == "nt":
        try:
            cfg_lines = cfg.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return
        version_ok = any(
            line.split("=", 1)[0].strip().lower() == "version"
            and line.split("=", 1)[1].strip().startswith(f"{major}.{minor}.")
            for line in cfg_lines
            if "=" in line
        )
        if not version_ok:
            return
        rel_parts = ("Lib", "site-packages")
    else:
        rel_parts = ("lib", f"python{major}.{minor}", "site-packages")
    current = venv
    for part in rel_parts:
        current = current / part
        if current.is_symlink():
            return
    if not current.is_dir():
        return
    try:
        resolved_venv = venv.resolve(strict=True)
        resolved_sp = current.resolve(strict=True)
        resolved_sp.relative_to(resolved_venv)
    except (OSError, ValueError):
        return
    site.addsitedir(str(resolved_sp))


_restore_sibling_venv_site_packages(_CORE)
sys.path.insert(0, str(_CORE / "src"))
from invoice_hub.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
