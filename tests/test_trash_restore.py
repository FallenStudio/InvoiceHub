"""Tests for safe native trash restoration and API undo endpoints."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.platform.trash import restore_from_trash
from invoice_hub.projections.summary import SUMMARY_HEADERS
from invoice_hub.storage import write_csv_rows

SAME_ORIGIN = {"Origin": "http://127.0.0.1:8766"}


def test_restore_from_trash_enforces_no_overwrite_and_no_symlink(tmp_path):
    bin_dir = tmp_path / "bin"
    orig_dir = tmp_path / "orig"
    bin_dir.mkdir()
    orig_dir.mkdir()

    recycled = bin_dir / "item.xml"
    recycled.write_text("<inv/>", encoding="utf-8")
    original = orig_dir / "item.xml"

    # Normal restore moves item back cleanly.
    restore_from_trash(recycled, original)
    assert original.is_file() and original.read_text(encoding="utf-8") == "<inv/>"
    assert not recycled.exists()

    # Refuses to overwrite an existing replacement file at original path.
    recycled2 = bin_dir / "item2.xml"
    recycled2.write_text("<new/>", encoding="utf-8")
    with pytest.raises(FileExistsError):
        restore_from_trash(recycled2, original)
    assert original.read_text(encoding="utf-8") == "<inv/>"
    assert recycled2.exists()

    # Refuses symlink source or symlink parent.
    link_src = bin_dir / "link.xml"
    link_src.symlink_to(original)
    with pytest.raises(OSError):
        restore_from_trash(link_src, orig_dir / "target.xml")

    link_parent = tmp_path / "link_parent"
    link_parent.symlink_to(orig_dir)
    with pytest.raises(OSError):
        restore_from_trash(recycled2, link_parent / "safe.xml")


def test_invoice_trash_and_restore_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr("invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics", lambda *args, **kwargs: None)
    app = create_app(tmp_path)
    state = app.state.invoice_hub
    watch = Path(state.active_profile.watch_dir)
    target = watch / "restore-me.xml"
    target.write_text("synthetic invoice", encoding="utf-8")
    write_csv_rows(
        state.invoices.invoice_summary_csv(),
        SUMMARY_HEADERS,
        [{"文件名": target.name, "文件路径": str(target), "发票号码": "9001", "开票金额": "113.00"}],
    )

    bin_dir = tmp_path / "fake-trash"
    bin_dir.mkdir()

    def fake_move(path: Path) -> Path:
        dest = bin_dir / path.name
        path.rename(dest)
        return dest

    monkeypatch.setattr("invoice_hub.services.invoice_trash.move_to_trash", fake_move)

    with TestClient(app, base_url="http://127.0.0.1:8766") as client:
        items = client.get("/api/v1/invoices").json()["items"]
        prep = client.post(
            "/api/v1/invoices/trash-jobs",
            json={"target_id": state.active_profile.id, "items": items},
            headers=SAME_ORIGIN,
        ).json()
        confirmed = client.post(
            f"/api/v1/invoices/trash-jobs/{prep['job_id']}/confirm",
            json={"confirmed": True},
            headers=SAME_ORIGIN,
        ).json()
        assert confirmed["state"] == "completed"
        assert confirmed["restorable"] is True
        assert "trashed_path" not in str(confirmed)
        assert not target.exists()

        restored = client.post(
            f"/api/v1/invoices/trash-jobs/{prep['job_id']}/restore",
            headers=SAME_ORIGIN,
        )
        assert restored.status_code == 200, restored.text
        payload = restored.json()
        assert payload["state"] == "restored"
        assert payload["restored_count"] == 1
        assert payload["restorable"] is False
        assert target.is_file()


def test_workspace_file_folder_and_company_trash_restore_round_trips(tmp_path, monkeypatch):
    monkeypatch.setattr("invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics", lambda *args, **kwargs: None)
    app = create_app(tmp_path)
    root = tmp_path / "客户资料" / "测试公司"
    (root / "成本发票").mkdir(parents=True)
    (root / "银行流水").mkdir(parents=True)
    custom_dir = root / "备份资料"
    custom_dir.mkdir()
    sample_doc = root / "银行流水" / "flow.csv"
    sample_doc.write_text("col1\nval1\n", encoding="utf-8")

    bin_dir = tmp_path / "fake-recycle"
    bin_dir.mkdir()
    counter = {"n": 0}

    def fake_move(path: Path) -> Path:
        counter["n"] += 1
        dest = bin_dir / f"{counter['n']}_{path.name}"
        path.rename(dest)
        return dest

    monkeypatch.setattr("invoice_hub.services.workspace_files.move_to_trash", fake_move)
    monkeypatch.setattr("invoice_hub.services.company_folders.move_to_trash", fake_move)

    with TestClient(app, base_url="http://127.0.0.1:8766") as client:
        detect = client.post("/api/v1/companies/detect", json={"root_dir": str(root)}, headers=SAME_ORIGIN).json()
        reg = client.post(
            "/api/v1/companies",
            json={"name": "测试公司", "root_dir": str(root), "revision": 0, "plan_hash": detect["plan_hash"], "taxpayer_periods": []},
            headers=SAME_ORIGIN,
        ).json()
        company_id = reg["company"]["id"]

        # 1. Workspace file trash & restore.
        tp = client.post(
            f"/api/v1/companies/{company_id}/directories/bank_flow_dir/files/trash/preview",
            json={"relative_paths": ["flow.csv"]},
            headers=SAME_ORIGIN,
        ).json()
        tc = client.post(
            f"/api/v1/companies/{company_id}/directories/bank_flow_dir/files/trash/{tp['job_id']}/confirm",
            json={"confirm": True, "plan_hash": tp["plan_hash"]},
            headers=SAME_ORIGIN,
        ).json()
        assert tc["status"] == "completed" and tc["restorable"] is True
        assert not sample_doc.exists()
        fr = client.post(
            f"/api/v1/companies/{company_id}/directories/bank_flow_dir/files/trash/{tp['job_id']}/restore",
            headers=SAME_ORIGIN,
        ).json()
        assert fr["status"] == "restored" and fr["restored"] == 1
        assert sample_doc.is_file()

        # 2. Import custom folder, trash it (also unregistering), and restore it via trash_id.
        comp_rev = client.get("/api/v1/companies").json()["revision"]
        imp = client.post(
            f"/api/v1/companies/{company_id}/folders/import",
            json={"path": str(custom_dir), "label": "备份资料", "role": "general", "revision": comp_rev},
            headers=SAME_ORIGIN,
        ).json()
        folder_key = imp["folder_id"]
        f_plan = client.post(
            f"/api/v1/companies/{company_id}/folders/{folder_key}/trash/preview",
            json={"revision": imp["revision"]},
            headers=SAME_ORIGIN,
        ).json()
        f_trashed = client.post(
            f"/api/v1/companies/{company_id}/folders/{folder_key}/trash",
            json={"revision": imp["revision"], "plan_hash": f_plan["plan_hash"], "confirm": True, "also_unregister": True},
            headers=SAME_ORIGIN,
        ).json()
        assert f_trashed["restorable"] is True and f_trashed["trash_id"]
        assert not custom_dir.exists()
        f_restored = client.post(
            f"/api/v1/companies/{company_id}/folders/trash/{f_trashed['trash_id']}/restore",
            headers=SAME_ORIGIN,
        ).json()
        assert f_restored["ok"] is True
        assert custom_dir.is_dir()
        assert any(sub["key"] == folder_key for sub in f_restored["company"]["subdirs"])

        # 3. Trash entire company and restore via trash_id.
        rev_before_co = client.get("/api/v1/companies").json()["revision"]
        co_plan = client.post(
            f"/api/v1/companies/{company_id}/trash-preview",
            json={"revision": rev_before_co},
            headers=SAME_ORIGIN,
        ).json()
        co_trashed = client.post(
            f"/api/v1/companies/{company_id}/trash",
            json={"revision": rev_before_co, "plan_hash": co_plan["plan_hash"], "confirm": True},
            headers=SAME_ORIGIN,
        ).json()
        assert co_trashed["restorable"] is True and co_trashed["trash_id"]
        assert not root.exists()
        assert all(c["id"] != company_id for c in client.get("/api/v1/companies").json()["companies"])

        co_restored = client.post(
            f"/api/v1/companies/trash/{co_trashed['trash_id']}/restore",
            headers=SAME_ORIGIN,
        ).json()
        assert co_restored["ok"] is True
        assert root.is_dir()
        assert any(c["id"] == company_id for c in client.get("/api/v1/companies").json()["companies"])
