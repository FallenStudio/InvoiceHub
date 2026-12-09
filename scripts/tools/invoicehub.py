"""Packaged CLI launcher; resolves its own core, never the caller's working directory."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from invoice_hub.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
