"""Isolated large XLSX round trips. Run with the test dependencies, optionally --libreoffice."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import multiprocessing
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from invoice_hub.api.app import create_app
from invoice_hub.bank import jierui, review_record
from invoice_hub.services import company_voucher_review as review
from invoice_hub.services.background_sync import BackgroundSyncService
from invoice_hub.services.company_voucher_versions import digest

MONTH = "2026-07"
BODY = {"from": MONTH, "to": MONTH, "confirm": True}


def application(folder):
    BackgroundSyncService.run_background_diagnostics = lambda *a, **kw: None
    return create_app(folder, config_path=str(folder / "fixture.json"))


def checked(response):
    if response.status_code != 200:
        raise RuntimeError(response.text[:500])
    return response.json()


def seed(folder, count, events, escapes):
    repo = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(repo / "tests"), str(repo)]
    from test_bank_vouchers import PURCHASE
    from test_voucher_pipeline import _sync, build

    (folder / "fixture.json").write_text(json.dumps({"watch_dir": "empty-watch", "runtime_dir": "runtime"}))
    app = application(folder)
    client = TestClient(app)
    root, url = build(app, client, folder)
    inputs = root / "成本发票"
    original = (inputs / "合成.xml").read_text(encoding="utf-8")

    for n in range(1, count):
        (inputs / f"合成{n}.xml").write_text(
            original.replace(PURCHASE["发票号码"], f"{1000 + n:020}"), encoding="utf-8")
    _sync(app, inputs)
    name = checked(client.post(url, json=BODY))["name"]
    file = root / "做账草稿" / name
    rows = jierui.read_review_xlsx(file)
    if sum(v.source.startswith("进项发票 ") for v in rows) != count:
        raise AssertionError("合成进项数量不符")
    book = load_workbook(file)
    for v in rows:
        v.review = {"baseline": review._baseline(review_record.snapshot(v)), "events": [
            {"action": "备注", "time": "2026-07-03T15:00:00", "changes": [],
             "note": f"{v.number}-{i:03}-" + ("x005F_复核" if escapes and not i else "核对事项" * 2) + "核对事项" * 121} for i in range(events)]}
    review_record.write(book[jierui.REVIEW_SHEET], rows)
    book.save(file)
    book.close()
    return file, url, len(rows)


def fingerprint(file):
    rows = jierui.read_review_xlsx(file)
    return {v.proof: hashlib.sha256(json.dumps(
        [v.number, v.source, v.approval, review_record.snapshot(v), v.review], sort_keys=True).encode()).digest() for v in rows}


def measure(folder, url, file, operation, editor, change):
    import resource

    client = TestClient(application(folder))
    path = url + "/" + file.name + "?compact=true"
    start = time.perf_counter()
    if operation == "read":
        data = checked(client.get(path))
        if data["source_error"]:
            raise AssertionError(data["source_error"])
    elif operation == "save":
        body = {"revision": digest(file), "vouchers": [change]}
        checked(client.put(path, json=body))
    else:
        before = digest(file)
        data = checked(client.post(url, json=BODY))
        if digest(file.parent / data["backup"]) != before:
            raise AssertionError("备份字节不符")
    elapsed = time.perf_counter() - start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    mib = peak / (1024**2 if sys.platform == "darwin" else 1024)
    print(f"{editor} {operation}: {elapsed:.3f}s, peak RSS {mib:.1f} MiB", flush=True)


def convert(folder, file):
    with tempfile.TemporaryDirectory(dir=folder) as out:
        subprocess.run(["soffice", "-env:UserInstallation=" + (folder / "profile").as_uri(),
                        "--headless", "--convert-to", "xlsx", "--outdir", out, str(file)],
                       check=True, timeout=180, stdout=subprocess.DEVNULL)
        file.write_bytes((Path(out) / file.name).read_bytes())


def run(folder, args):
    file, url, total = seed(folder, args.invoices, args.events, args.escapes)
    print(f"{total} vouchers × {args.events} events, {file.stat().st_size} bytes", flush=True)
    initial = folder / file.name
    initial.write_bytes(file.read_bytes())
    target = jierui.read_review_xlsx(file, event_slice=slice(0))[0]
    change = {"month": target.month, "number": target.number,
              "lines": [{"row": target.first_row, "summary": "已核对合成摘要"}]}
    expected = fingerprint(file)
    gc.collect()
    for editor in (["openpyxl", "LibreOffice"] if args.libreoffice else ["openpyxl"]):
        if editor == "LibreOffice":
            file.write_bytes(initial.read_bytes())
            convert(folder, file)
        if len(expected) != total or fingerprint(file) != expected:
            raise AssertionError(f"{editor} 另存改变了凭证或复核记录")
        for operation in ("read", "save", "regenerate"):
            process = multiprocessing.get_context("spawn").Process(
                target=measure, args=(folder, url, file, operation, editor, change))
            process.start()
            process.join()
            if process.exitcode:
                raise RuntimeError(f"{editor} {operation} failed")
            if operation == "save":
                saved = fingerprint(file)
                first = jierui.read_review_xlsx(file)[0]
                if (set(saved) != set(expected) or [k for k in expected if saved[k] != expected[k]] != [first.proof]
                        or first.lines[0]["summary"] != "已核对合成摘要"
                        or first.review["events"][:-1] != jierui.read_review_xlsx(initial)[0].review["events"]):
                    raise AssertionError("保存丢失修改或改变其他凭证")
                if editor == "LibreOffice":
                    convert(folder, file)
                    if fingerprint(file) != saved:
                        raise AssertionError("另存后修改丢失")
            if operation == "regenerate" and fingerprint(file) != saved:
                raise AssertionError("重生成改变了分录或历史")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--invoices", type=int, default=200)
    parser.add_argument("--events", type=int, default=80)
    parser.add_argument("--libreoffice", action="store_true")
    parser.add_argument("--escapes", action="store_true", help="Include literal x005F_ text in the first note.")
    options = parser.parse_args()
    if options.invoices < 1 or options.events < 1:
        parser.error("合成发票数和复核条数必须为正数")
    if sys.platform not in ("darwin", "linux"):
        parser.error("峰值内存测量仅支持 macOS 和 Linux")
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory).resolve(), options)
