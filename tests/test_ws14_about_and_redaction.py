"""Tests for WS-14: support-package real redaction and offline About endpoints."""
from __future__ import annotations

import json
import re
import sqlite3
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient

from invoice_hub.api.app import create_app
from invoice_hub.services.diagnostics import SupportPackageRedactor
from invoice_hub.storage import SQLiteRepository
from invoice_hub.version import (
    DEVELOPER_NAME,
    DEVELOPER_URL,
    PRODUCT_VERSION,
    SPONSOR_URL,
    WEBSITE_URL,
)

ROOT = Path(__file__).resolve().parents[1]


def test_support_package_redacts_home_username_company_paths_and_secrets_while_keeping_local_summary_intact(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda self, trigger="startup_sync": None,
    )
    fake_home = tmp_path / "Users" / "zhangsan_acct"
    company_root = fake_home / "财务客户" / "南通某精密机械有限公司"
    watch_dir = company_root / "成本发票"
    outbound_dir = company_root / "开具发票"
    watch_dir.mkdir(parents=True)
    outbound_dir.mkdir(parents=True)

    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USER", "zhangsan_acct")

    config_file = tmp_path / "app.local.json"
    config_file.write_text(
        json.dumps(
            {
                "watch_dir": str(watch_dir),
                "outbound_invoice_dir": str(outbound_dir),
                "runtime_dir": str(tmp_path / "runtime"),
                "recent_watch_dirs": [str(watch_dir), str(fake_home / "旧目录备份")],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    app = create_app(tmp_path, config_path=str(config_file))
    state = app.state.invoice_hub
    state.companies.create_company(
        {
            "revision": 0,
            "name": "南通某精密机械有限公司",
            "root_dir": str(company_root),
            "taxpayer_periods": [{"effective_from": "2020-01", "taxpayer_type": "general"}],
        }
    )

    # Inject sensitive tokens, email, phone, 18-char USCC tax ID, bank account, and raw paths into logs & events.
    gh_token = "ghp_" + "1234567890abcdefghijklmnop"
    note_path = "/" + "Users/zhangsan_acct/Desktop/票据"
    state.layout.server_stderr.parent.mkdir(parents=True, exist_ok=True)
    state.layout.server_stderr.write_text(
        f"ERROR loading {company_root}/账套.xlsx for USER=zhangsan_acct\n"
        "GET /static/sponsor/qr-alipay-39_9.png HTTP/1.1 200 OK\n"
        "GET /website/assets/sponsor-qr-wechat.png HTTP/1.1 200 OK\n"
        "POST /api/v1/about/links/sponsor HTTP/1.1 200 OK\n"
        "app.first_opened_at=2001-02-03T00:00:00Z\n"
        "Authorization: Bearer secret_paddle_token_998877\n"
        "access_token=my_super_secret_ocr_key contact=finance@client-corp.cn phone=13812345678\n"
        f"tax_id=91320600MA1X2Y3Z4W acct=6222021001123456789 token={gh_token}\n",
        encoding="utf-8",
    )
    state.append_event(
        "ocr.debug_sample",
        {
            "watch_path": str(watch_dir),
            "company": "南通某精密机械有限公司",
            "api_key": "ocr_inline_secret_value",
            "companion": {"first_opened_date": "2001-02-03", "days": 123},
            "links": {"sponsor": SPONSOR_URL},
            "operator_note": f"loaded from {note_path} by 13987654321",
        },
    )

    client = TestClient(app)

    # 1) Local Settings -> Diagnostics summary keeps real local paths for the local user.
    local_summary = client.get("/api/v1/diagnostics/summary").json()
    assert str(watch_dir) in local_summary["paths"]["watch_dir"]

    # Use a timestamp distinct from the server.started event retained in the export.
    state.repo.set_setting("app.first_opened_at", "2001-02-03T00:00:00Z")
    assert client.get("/api/v1/about").json()["companion"]["days"] > 1
    feedback = client.get("/api/v1/feedback")
    assert feedback.status_code == 200
    private = ["first_opened", "2001-02-03", "companion", "sponsor", "赞赏", "打赏"]
    for word in private:
        assert word not in feedback.text

    # 2) Exported support package applies deterministic redaction across all bundled files.
    exported = client.post("/api/v1/diagnostics/support-package")
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["manifest"]["redaction_applied"] is True
    assert payload["manifest"]["redaction_version"] == "1.0"
    assert "分享前请检查内容" in payload["manifest"]["share_review_notice"]
    assert "分享前请检查内容" in payload["share_review_notice"]

    forbidden_literals = [
        *private,
        "zhangsan_acct",
        "南通某精密机械有限公司",
        "secret_paddle_token_998877",
        "my_super_secret_ocr_key",
        "ocr_inline_secret_value",
        "finance@client-corp.cn",
        "13812345678",
        "13987654321",
        "91320600MA1X2Y3Z4W",
        "6222021001123456789",
        gh_token,
    ]

    assert "qr-alipay-39_9" in state.layout.server_stderr.read_text(encoding="utf-8")
    package_path = Path(payload["package_path"])
    with ZipFile(package_path) as archive:
        for member in archive.namelist():
            content = archive.read(member).decode("utf-8")
            for secret in forbidden_literals:
                assert secret not in content, f"Unredacted {secret!r} leaked in {member}"

        redacted_summary = json.loads(archive.read("diagnostic_summary.json").decode("utf-8"))
        assert redacted_summary["paths"]["watch_dir"] == "<WATCH_DIR>"
        assert "<HOME>" in archive.read("logs/server_stderr.txt").decode("utf-8") or "<COMPANY_DIR_#1>" in archive.read("logs/server_stderr.txt").decode("utf-8")
        stderr_txt = archive.read("logs/server_stderr.txt").decode("utf-8")
        assert "[REDACTED:TOKEN]" in stderr_txt
        assert "[REDACTED:SECRET]" in stderr_txt
        assert "[REDACTED:EMAIL]" in stderr_txt
        assert "[REDACTED:PHONE]" in stderr_txt
        assert "[REDACTED:TAX_ID]" in stderr_txt
        assert "[REDACTED:BANK_ACCOUNT]" in stderr_txt

        events_txt = archive.read("events_tail.json").decode("utf-8")
        assert "<WATCH_DIR>" in events_txt
        assert "<COMPANY_#1>" in events_txt
        assert "[REDACTED:SECRET]" in events_txt


def test_redactor_preserves_lowercase_sha256_and_target_ids() -> None:
    sha = "a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef0123456789abcdef0"
    target_id = "target_91320600abcdef1234"
    synthetic_home = "/" + "Users/alice_dev"
    redactor = SupportPackageRedactor(home_dir=synthetic_home, username="alice_dev")
    text = f"sha256={sha} target={target_id} path={synthetic_home}/work"
    out = redactor.redact_text(text)
    assert sha in out
    assert target_id in out
    assert "alice_dev" not in out
    assert "<HOME>/work" in out


def test_offline_about_endpoints_and_allowlisted_links_never_touch_network(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda self, trigger="startup_sync": None,
    )
    app = create_app(tmp_path)

    def forbid_network(*_args, **_kwargs):
        raise AssertionError("Offline about endpoints must never initiate network requests")

    app.state.invoice_hub._update_service.transport = forbid_network
    client = TestClient(app)

    about = client.get("/api/v1/about").json()
    assert about["developer"] == {"name": DEVELOPER_NAME, "url": DEVELOPER_URL}
    assert about["links"]["website"] == "/website/"
    assert about["links"]["website_online"] == WEBSITE_URL
    assert about["links"]["developer"] == DEVELOPER_URL

    notes = client.get("/api/v1/about/release-notes")
    assert notes.status_code == 200
    notes_json = notes.json()
    assert notes_json["version"] == PRODUCT_VERSION
    assert any("库存与开票" in item for group in notes_json["highlights"] for item in group["items"])

    privacy = client.get("/api/v1/about/privacy")
    assert privacy.status_code == 200
    privacy_json = privacy.json()
    assert "本地优先" in privacy_json["summary"]
    notice = "\n".join(section["body"] for section in privacy_json["sections"])
    public_notice = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    for phrase in ("12366", "月份和地区代码", "本地缓存", "第三方模型服务", "吊销配对", "凭据管理器", "参数字段名", "最早", "回填"):
        assert phrase in notice and phrase in public_notice
    assert "默认允许联网" in notice and "默认允许联网" in public_notice
    assert "无法收回" in notice and "无法收回" in public_notice
    items = " ".join(item for group in notes_json["highlights"] for item in group["items"])
    assert "Agent 与 MCP" in items and "凭证分录" in items

    ack = client.get("/api/v1/about/acknowledgements")
    assert ack.status_code == 200
    ack_json = ack.json()
    assert ack_json["project_license"] == "AGPL-3.0-or-later"
    component_names = {item["name"] for group in ack_json["groups"] for item in group["items"]}
    for component in ("Tauri", "objc2", "objc2-app-kit", "objc2-foundation", "security-framework"):
        assert any(component in name.split(" / ") for name in component_names)
    pillow_items = [item for group in ack_json["groups"] for item in group["items"] if "Pillow" in item["name"]]
    assert pillow_items and "MIT-CMU" in pillow_items[0]["license"] and "HPND" not in pillow_items[0]["license"]
    sources = ack_json.get("public_data_sources") or []
    assert any("fgk.chinatax.gov.cn" in item["source"] for item in sources)
    assert any("znhd." in item["source"] for item in sources)
    assert any("12366.chinatax.gov.cn" in item["source"] for item in sources)
    disclaimer = ack_json.get("learning_disclaimer") or {}
    assert "免责声明" in disclaimer.get("title", "")
    assert "学习" in disclaimer.get("summary", "")
    assert any("税费种认定" in point for point in disclaimer.get("points", []))

    opened: list[str] = []
    monkeypatch.setattr("invoice_hub.services.about.open_external_url", opened.append)
    for key in ("developer", "website_online", "privacy", "notices"):
        res = client.post(f"/api/v1/about/links/{key}", json={})
        assert res.status_code == 200
        assert res.json() == {"ok": True, "link_key": key}
    assert DEVELOPER_URL in opened
    assert WEBSITE_URL in opened
    # Relative local website path must stay blocked on open_about_link (use open-local-page instead).
    assert client.post("/api/v1/about/links/website", json={}).status_code == 400


def test_root_privacy_and_third_party_notices_match_current_version_and_tauri_stack() -> None:
    privacy_text = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    notices_text = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "本地优先" in privacy_text
    assert "诊断支持包" in privacy_text
    assert f"`{PRODUCT_VERSION}`" in notices_text
    assert "0.3.0-alpha.2" not in notices_text
    assert "tauri" in notices_text.casefold()
    assert "fgk.chinatax.gov.cn" in notices_text
    assert "税费种认定" in notices_text
    assert "educational" in notices_text.casefold()
    assert "| Pillow | 12.3.0 | MIT-CMU |" in notices_text
    for font_name in ("ZCOOL KuaiLe", "Nunito", "Zen Maru Gothic", "Noto Sans SC"):
        assert font_name in notices_text
    for ofl_rel in (
        "web/static/skins/ink-pulse/fonts/OFL-DelaGothicOne.txt",
        "web/static/skins/ink-pulse/fonts/OFL-ZCOOLKuaiLe.txt",
        "web/static/skins/animal-island/fonts/OFL-Nunito.txt",
        "web/static/skins/animal-island/fonts/OFL-ZenMaruGothic.txt",
        "web/static/skins/animal-island/fonts/OFL-NotoSansSC.txt",
    ):
        assert ofl_rel in notices_text
        assert (ROOT / ofl_rel).is_file() and (ROOT / ofl_rel).stat().st_size > 0, ofl_rel


def test_about_companion_days_persists_once_backfills_earliest_event_and_hides_invalid_data(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "invoice_hub.services.background_sync.BackgroundSyncService.run_background_diagnostics",
        lambda self, trigger="startup_sync": None,
    )
    app = create_app(tmp_path)

    def forbid_network(*_args, **_kwargs):
        raise AssertionError("About companion endpoint must remain strictly offline")

    app.state.invoice_hub._update_service.transport = forbid_network
    client = TestClient(app)

    repo = app.state.invoice_hub.repo
    first_recorded = repo.get_setting("app.first_opened_at")
    assert first_recorded

    def forbid_initialization():
        raise AssertionError("GET must not initialize the counter")

    monkeypatch.setattr(repo, "ensure_first_opened_at", forbid_initialization)
    about = client.get("/api/v1/about").json()
    assert about["companion"]["days"] >= 1
    assert about["companion"]["first_opened_date"]
    assert about["links"]["sponsor"] == SPONSOR_URL
    assert repo.get_setting("app.first_opened_at") == first_recorded

    # Existing installation upgrade: backfill from earliest historical event without overwriting later.
    past_dt = datetime.now(timezone.utc) - timedelta(days=42)
    past_iso = past_dt.isoformat()
    legacy_db = tmp_path / "legacy.db"
    legacy_repo = SQLiteRepository(legacy_db)
    legacy_repo.init_db()
    with legacy_repo.session() as conn:
        conn.executemany(
            "INSERT INTO events(event_type, payload_json, error_json, created_at) VALUES('test', '{}', '{}', ?)",
            [(value,) for value in ("!bad", "0000-01-01", "2099-01-01T00:00:00Z", first_recorded, past_iso)],
        )
    backfilled = legacy_repo.ensure_first_opened_at()
    assert backfilled == past_iso
    assert legacy_repo.ensure_first_opened_at() == past_iso

    # The raw SQLite value never leaves the repository via the endpoint.
    app.state.invoice_hub.repo.set_setting("app.first_opened_at", past_iso)
    about_past = client.get("/api/v1/about").json()
    expected_days = (datetime.now().astimezone().date() - past_dt.astimezone().date()).days + 1
    assert about_past["companion"]["days"] == expected_days

    future_iso = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    for invalid in (future_iso, "bad", "2026-02-30T00:00:00Z", "2026-01-01", "", "0001-01-01T00:00:00+08:00"):
        repo.set_setting("app.first_opened_at", invalid)
        assert client.get("/api/v1/about").json()["companion"] is None
        assert repo.get_setting("app.first_opened_at") == invalid
        legacy_repo.set_setting("app.first_opened_at", invalid)
        assert legacy_repo.ensure_first_opened_at() is None
        assert legacy_repo.get_setting("app.first_opened_at") == invalid

    with repo.session() as conn:
        conn.execute("DELETE FROM settings WHERE key = 'app.first_opened_at'")
    assert client.get("/api/v1/about").json()["companion"] is None
    assert repo.get_setting("app.first_opened_at", "missing") == "missing"

    original_read = repo.get_setting

    def fail_counter_read(key, *args):
        if key == "app.first_opened_at":
            raise sqlite3.OperationalError("synthetic read failure")
        return original_read(key, *args)

    monkeypatch.setattr(repo, "get_setting", fail_counter_read)
    assert client.get("/api/v1/about").json()["companion"] is None

    # Allowlisted sponsor link opens the fixed website #sponsor URL.
    opened: list[str] = []
    monkeypatch.setattr("invoice_hub.services.about.open_external_url", opened.append)
    res = client.post("/api/v1/about/links/sponsor", json={})
    assert res.status_code == 200
    assert res.json() == {"ok": True, "link_key": "sponsor"}
    assert opened == [SPONSOR_URL]

    assert SPONSOR_URL == WEBSITE_URL + "#sponsor"
    assert SPONSOR_URL in (ROOT / ".github/FUNDING.yml").read_text(encoding="utf-8")


def test_distributed_dependencies_are_listed_with_their_versions() -> None:
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    # Split paired entries (e.g. hmac / sha2) so a version cannot match a different component.
    listed = set()
    component_table = notices.split("| Component |", 1)[1].split("\n\n", 1)[0]
    for line in component_table.splitlines():
        if not line.startswith("| "):
            continue
        name, version = (field.strip() for field in line.split("|")[1:3])
        names = "tauri / tauri-build" if name.startswith("Tauri (") else name.split(" (")[0]
        for component, pin in zip(names.split(" / "), version.split(" (")[0].split(" / "), strict=True):
            listed.add((component.lower().replace(" ", "-"), pin))

    frontend = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    required = set(frontend["dependencies"].items())
    for platform in ("macos-arm64", "windows-x64"):
        lock = (ROOT / f"requirements/{platform}-py314.lock").read_text(encoding="utf-8")
        required.update(re.findall(r"^([\w.-]+)==(\S+)", lock.lower(), re.MULTILINE))
    manifest = tomllib.loads((ROOT / "src-tauri/Cargo.toml").read_text(encoding="utf-8"))
    groups = [manifest["dependencies"], manifest["build-dependencies"]]
    groups.extend(target["dependencies"] for target in manifest["target"].values())
    for group in groups:
        for name, spec in group.items():
            version = spec if isinstance(spec, str) else spec["version"]
            required.add((name, version.removeprefix("=")))
    assert not required - listed
