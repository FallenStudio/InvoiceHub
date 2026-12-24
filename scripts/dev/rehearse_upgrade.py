"""Exercise the public v1.0.0 and current Python cores against disposable synthetic state."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "ba259c3f5d16b360979390b84170b26f5e6908a3"
NUMBER = "10000000000000000017"


def _exercise(code: Path, live: Path, stage: str) -> None:
    import json

    # Start each phase in a fresh interpreter. A parent venv may have an editable
    # checkout, so verify which code answered before accepting the replay.
    sys.path.insert(0, str(code / "src"))
    from fastapi.testclient import TestClient

    from invoice_hub.api import app
    from invoice_hub.targets.paths import load_config

    assert Path(app.__file__).resolve().is_relative_to(code / "src")
    state = live / "state"
    company = live / "合成 公司"
    watch = company / "成本发票"
    config = state / "config/app.local.json"
    if stage == "seed":
        sys.path.insert(1, str(code / "tests"))
        from test_company_vouchers import _company_folder

        _company_folder(company)
        watch.mkdir()
        shutil.copyfile(live.parent / "sample.xml", watch / "合成.xml")
        load_config(code, str(config), initial_state_dir=state)
        payload = json.loads(config.read_text(encoding="utf-8"))
        payload["watch_dir"] = str(watch)
        config.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    # No lifespan, HTTP listener, daemon or online diagnostics. Only a local,
    # explicitly requested rebuild touches these disposable projections.
    api = app.create_app(code, str(config), initial_state_dir=state)
    client = TestClient(api)
    profile = api.state.invoice_hub.active_profile
    assert Path(profile.watch_dir) == watch
    assert Path(profile.state_dir).is_relative_to(state / "runtime/targets")
    identity = live.parent / "profile.txt"
    if stage == "seed":
        identity.write_text(profile.id, encoding="ascii")
    assert identity.read_text(encoding="ascii") == profile.id

    def request(method, path, body=None):
        reply = client.request(method, "/api/v1/" + path, json=body)
        assert reply.status_code == 200, (stage, method, path, reply.status_code)
        result = reply.json()
        assert result.get("ok", True), (stage, method, path)
        return result

    if stage == "seed":
        request("POST", "companies", {"name": "合成公司", "root_dir": str(company), "revision": 0})
        request("PUT", "preferences", {"startup_surface": "browser", "allow_print_popups": False})
    companies = request("GET", "companies")["companies"]
    assert len(companies) == 1 and companies[0]["name"] == "合成公司"
    base = "companies/" + companies[0]["id"]
    if stage in {"seed", "upgrade"}:
        request("POST", "bridge/rebuild")
    if stage == "seed":
        request("PATCH", "invoices/0/manual-fields", {"fields": {"销售方": "合成手改销售方"}})
        tag = request("PUT", "invoice-tags", {"revision": 0, "tags": [
            {"name": "待核实", "color": "#E5484D", "meaning": ""}
        ]})["tags"][0]
        request("PUT", base + "/invoice-tags", {"revision": 0, "changes": {NUMBER: [tag["id"]]}})
        request("PUT", base + "/projects/assignments", {"revision": 0, "assignments": {NUMBER: "合成项目"}})
    if stage == "upgrade":
        request("PUT", "preferences", {"allow_print_popups": True})
    prefs = request("GET", "preferences")["preferences"]
    assert prefs["startup_surface"] == "browser"
    assert prefs["allow_print_popups"] == (stage in {"upgrade", "restart"})
    invoice = request("GET", "invoices/0")["invoice"]
    assert invoice["seller"] == "合成手改销售方" and invoice["invoice_number"] == NUMBER
    assert [invoice[key] for key in ("pretax_amount", "tax_amount", "amount")] == ["200.00", "26.00", "226.00"]
    tags = request("GET", "invoice-tags")["tags"]
    assert len(tags) == 1 and tags[0]["name"] == "待核实"
    rows = request("GET", base + "/directories/cost_invoice_dir/invoices")["items"]
    assert len(rows) == 1 and rows[0]["tags"] == [tags[0]["id"]]
    projects = request("GET", base + "/projects")
    assert projects["checks_ok"] and projects["manual_invoices"][0]["invoice_number"] == NUMBER
    assert projects["projects"][0]["project"] == "合成项目"
    workbook = next((company / "做账草稿").glob("*.xlsx"))
    draft = request("GET", base + "/voucher-drafts/" + workbook.name)
    assert (draft["approved"], draft["blocked"]) == (1, 1)
    assert draft["vouchers"][0]["debit_total"] == "1000.00"
    assert draft["vouchers"][1]["credit_total"] == "800.00"
    print(f"{stage}: company, target, preferences, manual edit, amounts, tags, project, vouchers OK")


def _hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from scripts.dev.generate_synthetic_release_fixture import _xml_bytes

    if not __debug__:
        raise RuntimeError("Run this assertion-based rehearsal without -O")
    with tempfile.TemporaryDirectory(prefix="invoicehub-upgrade-") as tmp:
        sandbox = Path(tmp).resolve()
        old, live = sandbox / "old", sandbox / "live"
        live.mkdir()
        (sandbox / "sample.xml").write_bytes(_xml_bytes())
        # Pin the public release, never import arbitrary refs or user-supplied fixtures.
        archive = subprocess.check_output(
            ["git", "-c", "core.autocrlf=false", "archive", "--format=zip", BASE, "src", "tests", "web"],
            cwd=ROOT,
        )
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            z.extractall(old)
        env = {k: v for k, v in os.environ.items() if not k.startswith("INVOICE_HUB_")}
        env.update(HOME=str(sandbox), USERPROFILE=str(sandbox), LOCALAPPDATA=str(sandbox),
                   APPDATA=str(sandbox), INVOICE_HUB_DISABLE_OPEN="1")

        def phase(code: Path, stage: str) -> None:
            subprocess.run(
                [sys.executable, "-I", "-B", "-c",
                 "import runpy,sys; from pathlib import Path; "
                 "runpy.run_path(sys.argv[1])['_exercise'](Path(sys.argv[2]), Path.cwd(), sys.argv[3])",
                 str(Path(__file__).resolve()), str(code), stage],
                cwd=live, env=env, check=True, timeout=90,
            )

        print(f"v1.0.0 {BASE} -> current source, synthetic only", flush=True)
        phase(old, "seed")
        before = _hashes(live)
        backup = sandbox / "before"
        shutil.copytree(live, backup)
        phase(ROOT, "upgrade")
        phase(ROOT, "restart")
        after = _hashes(live)
        for name, digest in before.items():
            if name.endswith((".xml", "app.local.json", "发票标签.json", "项目归属.json", "companies.json",
                              "invoice_tags.json", "manual_overrides.json")) or "/做账草稿/" in name:
                assert after.get(name) == digest, name
        # Keep both generations. Restore the original absolute paths, since they
        # identify the active target and key the individual manual overrides.
        saved = sandbox / "after"
        live.rename(saved)
        shutil.copytree(backup, live)
        assert _hashes(live) == before
        phase(old, "rollback")
        assert _hashes(saved) == after and _hashes(backup) == before
        print("Both snapshots intact. No desktop host or live user data exercised.")


if __name__ == "__main__":
    main()
