import json
import time
from types import SimpleNamespace

import pytest

from invoice_hub.platform import host_rpc
from invoice_hub.services.file_preview import FilePreviewService
from invoice_hub.services.sources import SourceService
from invoice_hub.storage.source_adapters import Mounted, SourceError, safe_name
from test_monitoring import _sample_xml


def hang_worker(pipe, profile, root, kind, data):
    import os
    if os.name != 'nt':
        os.setsid()
    time.sleep(60)


def wait(service, sid):
    until = time.monotonic() + 30
    while time.monotonic() < until:
        with service.lock:
            running = sid in service.tasks
        if not running:
            return service.get(sid)
        time.sleep(.05)
    pytest.fail('source task did not stop')


@pytest.fixture
def service(tmp_path):
    result = SourceService(tmp_path / 'private', previews=FilePreviewService(),
                           companies=SimpleNamespace(get_company=lambda _: {'company': {'name': '合成', 'taxpayer_periods': []}}))
    yield result
    result.close()


def source(service, path):
    path.mkdir(exist_ok=True)
    return service.add({'protocol': 'mounted', 'name': '合成共享', 'root': str(path)})['id']


@pytest.fixture
def source_vault(monkeypatch):
    entries = {}
    monkeypatch.setattr(host_rpc, "credential_store_available", lambda: True)
    monkeypatch.setattr(host_rpc, "source_askpass_executable", lambda: "/synthetic/askpass")
    monkeypatch.setattr(host_rpc, "credential_put", lambda key, secret: entries.__setitem__(key, secret))
    monkeypatch.setattr(host_rpc, "credential_delete", lambda key: entries.pop(key, None))
    monkeypatch.setattr(host_rpc, "credential_get", entries.get)
    return entries


def sftp_source(service):
    return service.add({
        "protocol": "sftp", "name": "合成来源", "root": "/invoices",
        "host": "example.invalid", "username": "reader", "port": 22,
    })


def test_sftp_credential_api_keeps_secret_out_of_responses_registry_and_support(tmp_path, source_vault, monkeypatch):
    from zipfile import ZipFile

    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app

    app = create_app(tmp_path / "app")
    service = app.state.server_sources
    source = sftp_source(service)
    sid = source["id"]
    endpoint = f"/api/v1/sources/{sid}"
    credential_url = endpoint + "/credential"
    secret = "  合成测试段 \\  "
    payload = {"revision": 1, "auth_mode": "credential_password", "secret": secret}
    with TestClient(app, base_url=host_rpc.HOST_RPC_EXPECTED_ORIGIN) as client:
        assert client.put(credential_url, json=payload, headers={"Origin": "https://example.invalid"}).status_code == 403
        rebound = client.put(credential_url, json=payload, headers={
            "Host": "example.invalid", "Origin": "http://example.invalid",
        })
        assert rebound.status_code == 403 and not source_vault
        invalid = client.put(credential_url, json={**payload, "unknown_field": secret})
        assert invalid.status_code == 422 and "合成测试段" not in invalid.text
        misplaced = client.post("/api/v1/sources", json={"secret": secret})
        assert misplaced.status_code == 422 and "合成测试段" not in misplaced.text
        assert client.put(credential_url, json={**payload, "secret": secret * 3000}).status_code == 413
        with monkeypatch.context() as isolated:
            isolated.setattr(host_rpc, "credential_store_available", lambda: False)
            unavailable = client.put(credential_url, json=payload)
            assert unavailable.status_code == 503
            assert unavailable.json()["detail"]["code"] == "credential_store_unavailable"
        assert source["auth_mode"] == "ssh_agent" and source["has_credential"] is False
        response = client.put(credential_url, json=payload)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        assert response.json()["source"]["has_credential"] is True
        old_handle, = source_vault
        assert source_vault[old_handle] == secret
        assert "合成测试段" not in service.registry.read_text(encoding="utf-8")
        assert client.put(credential_url, json=payload).status_code == 409
        assert source_vault == {old_handle: secret}
        response = client.put(credential_url, json={**payload, "revision": 2, "secret": "替换测试段"})
        assert response.json()["source"]["revision"] == 3
        new_handle, = source_vault
        assert new_handle != old_handle
        for path in (endpoint, "/api/v1/sources", endpoint + "/entries"):
            body = client.get(path).text
            assert all(value not in body for value in (old_handle, new_handle, "合成测试段", "替换测试段"))
        assert client.get(credential_url).status_code == 405
        support = client.post("/api/v1/diagnostics/support-package")
        assert support.status_code == 200
        with ZipFile(support.json()["package_path"]) as archive:
            for member in archive.namelist():
                assert all(value.encode() not in archive.read(member) for value in (new_handle, "合成测试段", "替换测试段"))
        deleted = client.delete(credential_url, params={"revision": 3}).json()["source"]
        assert deleted["auth_mode"] == "credential_password" and deleted["connection"] == "auth_required"
        assert deleted["has_credential"] is False and not source_vault
        assert client.put(credential_url, json={**payload, "revision": 4}).status_code == 200
        assert client.delete(endpoint, params={"revision": 5}).status_code == 200
        assert client.get(endpoint).status_code == 404 and not source_vault


def test_credential_publication_failure_preserves_old_handle_and_recovers_on_explicit_write(service, source_vault, monkeypatch):
    sid = sftp_source(service)["id"]
    service.put_credential(sid, 1, "credential_password", "first sample")
    original, = source_vault
    save = service._save

    def fail_publication(profiles=None):
        if profiles and profiles[sid].get("revision") == 3:
            raise OSError("synthetic publication failure")
        save(profiles)

    with monkeypatch.context() as failure:
        failure.setattr(service, "_save", fail_publication)
        with pytest.raises(OSError, match="publication"):
            service.put_credential(sid, 2, "credential_password", "second sample")
    registry = json.loads(service.registry.read_text(encoding="utf-8"))["sources"][0]
    candidate = registry["pending_credential_cleanup"]
    assert registry["credential_id"] == original and registry["revision"] == 2
    assert set(source_vault) == {candidate, original}
    reopened = SourceService(service.root, previews=service.previews, companies=service.companies)
    reopened.put_credential(sid, 2, "credential_password", "third sample")
    assert list(source_vault.values()) == ["third sample"]
    assert reopened.get(sid)["revision"] == 3


def test_failed_vault_deletion_keeps_cleanup_reference_and_revokes_active_access(service, source_vault, monkeypatch):
    sid = sftp_source(service)["id"]
    service.put_credential(sid, 1, "credential_password", "one synthetic fixture")
    handle, = source_vault

    def unavailable(_):
        raise host_rpc.CredentialStoreUnavailable("synthetic unavailable")

    with monkeypatch.context() as failure:
        failure.setattr(host_rpc, "credential_delete", unavailable)
        with pytest.raises(host_rpc.CredentialStoreUnavailable):
            service.delete_credential(sid, 2)
    profile = service.get(sid)
    assert profile["revision"] == 3 and profile["has_credential"] is False
    assert profile["connection"] == "auth_required" and handle in source_vault
    assert service.profiles[sid]["pending_credential_cleanup"] == handle
    service.delete_credential(sid, profile["revision"])
    assert not source_vault and service.profiles[sid]["pending_credential_cleanup"] is None


def test_source_registry_conflict_or_link_never_changes_the_vault(service, source_vault):
    sid = sftp_source(service)["id"]
    other = SourceService(service.root, previews=service.previews, companies=service.companies)
    service.put_credential(sid, 1, "credential_password", "one")
    with pytest.raises(SourceError) as conflict:
        other.put_credential(sid, 1, "credential_password", "two")
    assert conflict.value.code == "revision_conflict" and list(source_vault.values()) == ["one"]
    service.registry.write_text("{broken", encoding="utf-8")
    with pytest.raises(SourceError):
        service.delete_credential(sid, 2)
    assert list(source_vault.values()) == ["one"] and service.registry.read_text(encoding="utf-8") == "{broken"
    target = service.registry.with_name("preserve.json")
    service.registry.rename(target)
    service.registry.symlink_to(target)
    with pytest.raises(SourceError) as unsafe:
        service.delete_credential(sid, 2)
    assert unsafe.value.code == "registry_unreadable"
    assert service.registry.is_symlink() and target.read_text(encoding="utf-8") == "{broken"


def test_host_key_change_revokes_credential_and_keeps_previous_snapshot(service, source_vault):
    sid = sftp_source(service)["id"]
    profile = service.profiles[sid]
    first_key = "SHA256:synthetic-first"
    second_key = "SHA256:synthetic-second"
    profile["candidate_keys"] = {first_key: "synthetic-key-one", second_key: "synthetic-key-two"}
    service.confirm(sid, 1, first_key)
    service.put_credential(sid, 2, "credential_password", "synthetic password")
    service.snapshots[sid] = {"generation": "synthetic-complete"}
    updated = service.confirm(sid, 3, second_key)
    assert updated["connection"] == "auth_required" and not updated["has_credential"]
    assert updated["generation"] == "synthetic-complete" and not source_vault
    with pytest.raises(SourceError) as missing:
        service.start(sid, "scan")
    assert missing.value.code == "auth_required"


def test_mounted_scan_summary_preview_offline_and_incremental(service, tmp_path):
    root = tmp_path / 'share'
    sid = source(service, root)
    (root / '子目录').mkdir()
    path = root / '子目录/a.xml'
    path.write_text(_sample_xml(), encoding="utf-8")
    original = path.read_bytes()
    service.start(sid, 'scan')
    assert wait(service, sid)['connection'] == 'online'
    listing = service.entries(sid)
    folder = listing['items'][0]
    assert folder['name'] == '子目录' and listing['scope']['files'] == 1
    entry = service.entries(sid, folder['id'])['items'][0]
    assert entry['relative'] == '子目录/a.xml'
    with pytest.raises(SourceError, match='副本'):
        service.preview(sid, entry['id'])
    service.start(sid, 'summary')
    result = wait(service, sid)
    assert result['sync'] == 'idle', result
    summary = service.summary(sid)
    assert summary['available'] and summary['count'] == 1
    assert summary['ledger']['checks_ok']
    cold = summary['stats']['parsed']
    assert cold >= 1
    assert service.preview(sid, entry['id'])['preview_type'] == 'text'
    service.start(sid, 'summary')
    assert wait(service, sid)['sync'] == 'idle'
    assert service.summary(sid)['stats']['parsed'] == 0
    service.cancel(sid, disconnect=True)
    with pytest.raises(SourceError, match='离线'):
        service.preview(sid, entry['id'])
    preview = service.preview(sid, entry['id'], allow_stale=True)
    assert preview['stale']
    assert 'Invoice' in service.preview_content(sid, preview['job_id'])
    with pytest.raises(SourceError, match='租约'):
        service.clear_cache(sid)
    assert path.read_bytes() == original
    assert sorted(p.relative_to(root).as_posix() for p in root.rglob('*')) == ['子目录', '子目录/a.xml']


def test_listing_readable_count_uses_whole_subtree_not_filter_or_metadata(service, tmp_path):
    root = tmp_path / 'share'
    sid = source(service, root)
    for name in ['empty', 'unsupported', 'readable/nested']:
        (root / name).mkdir(parents=True)
    (root / 'unsupported/readme.txt').write_text('synthetic', encoding="utf-8")
    (root / 'readable/nested/a.XML').write_text(_sample_xml(), encoding="utf-8")
    (root / 'readable/picture.png').write_bytes(b'synthetic metadata only')
    service.start(sid, 'scan')
    assert wait(service, sid)['sync'] == 'idle'
    listing = service.entries(sid)
    ids = {entry['name']: entry['id'] for entry in listing['items']}
    assert listing['scope']['files'] == 3
    assert listing['scope']['readable_files'] == 2
    assert service.entries(sid, ids['empty'])['scope']['readable_files'] == 0
    unsupported = service.entries(sid, ids['unsupported'])
    assert unsupported['scope']['readable_files'] == 0
    assert unsupported['items'][0]['name'] == 'readme.txt'
    filtered = service.entries(sid, ids['readable'], keyword='no-match')
    assert filtered['items'] == []
    assert filtered['scope']['readable_files'] == 2


def test_incomplete_scan_keeps_snapshot_and_rejects_root_replacement(service, tmp_path):
    root = tmp_path / 'share'
    sid = source(service, root)
    (root / 'a.xml').write_text(_sample_xml(), encoding="utf-8")
    service.start(sid, 'scan')
    before = wait(service, sid)['generation']
    (root / 'escape').symlink_to(tmp_path, target_is_directory=True)
    service.start(sid, 'scan')
    failed = wait(service, sid)
    assert failed['generation'] == before and failed['sync'] == 'failed'
    assert service.entries(sid)['count'] == 1
    (root / 'escape').unlink()
    root.rename(tmp_path / 'old')
    root.mkdir()
    service.start(sid, 'scan')
    assert wait(service, sid)['connection'] == 'root_changed'
    assert service.get(sid)['generation'] == before


def test_cancel_is_immediate_and_health_does_not_wait_on_network(tmp_path):
    service = SourceService(tmp_path / 'private', previews=FilePreviewService(), companies=None, worker_target=hang_worker)
    try:
        sid = source(service, tmp_path / 'share')
        service.start(sid, 'scan')
        started = time.monotonic()
        service.cancel(sid, disconnect=True)
        assert service.list()['sources'][0]['connection'] == 'offline'
        assert time.monotonic() - started < .5
        assert wait(service, sid)['generation'] == ''
    finally:
        service.close()


def test_restart_recovers_unknown_without_fabricating_empty_snapshot(service, tmp_path):
    sid = source(service, tmp_path / 'share')
    service.start(sid, 'scan')
    generation = wait(service, sid)['generation']
    payload = json.loads(service.registry.read_text(encoding="utf-8"))
    payload['sources'][0]['sync'] = 'downloading'
    service.registry.write_text(json.dumps(payload), encoding="utf-8")
    restored = SourceService(service.root, previews=service.previews, companies=service.companies)
    try:
        state = restored.get(sid)
        assert state['snapshot'] == 'unknown' and state['generation'] == generation
        assert state['error_code'] == 'interrupted'
    finally:
        restored.close()


def test_failed_publication_does_not_promote_memory_pointers(service, tmp_path, monkeypatch):
    sid = source(service, tmp_path / 'share')
    old_profile = dict(service.profiles[sid])
    def fail(*args, **kwargs):
        raise OSError('injected full disk')
    monkeypatch.setattr('invoice_hub.services.sources.atomic_write_json', fail)
    with pytest.raises(OSError):
        service._commit(sid, service.profiles[sid], 'scan', {},
                        {'entries': [], 'root_identity': [1, 2], 'strength': 'synthetic'})
    assert service.snapshots[sid] == {}
    assert service.profiles[sid] == old_profile


def test_unnumbered_remote_invoices_keep_distinct_opaque_families(service, tmp_path):
    root = tmp_path / 'share'
    sid = source(service, root)
    xml = _sample_xml().replace('<invoiceNo>25322000000043426430</invoiceNo>', '')
    for name in ('a.xml', 'b.xml'):
        (root / name).write_text(xml, encoding="utf-8")
    service.start(sid, 'scan')
    wait(service, sid)
    service.start(sid, 'summary')
    state = wait(service, sid)
    assert state['sync'] == 'idle', state
    result = service.summary(sid)
    assert len({item['source_path'] for item in result['items']}) == 2
    assert all(len(item['source_path']) == 32 for item in result['items'])
    assert result['ledger']['merged_copies']['input'] == 0


@pytest.mark.parametrize('name', ['..', '../escape', 'a/b', r'a\b', 'CON', 'trailing.', 'a\x00b'])
def test_rejects_unsafe_names(name):
    with pytest.raises(SourceError):
        safe_name(name)


def test_source_isolation_fingerprints_and_no_uri_as_path(service, tmp_path):
    root = tmp_path / 'share'
    one, two = source(service, root), source(service, root)
    (root / 'a.xml').write_text(_sample_xml(), encoding="utf-8")
    for sid in (one, two):
        service.start(sid, 'scan')
        wait(service, sid)
    entry = service.entries(one)['items'][0]
    with pytest.raises(SourceError):
        service.preview(two, entry['id'])
    with pytest.raises(SourceError):
        service.add({'protocol': 'mounted', 'name': 'bad', 'root': 'sftp://host/root'})
    remote = service.add({'protocol': 'sftp', 'name': 'SSH', 'root': '/invoices', 'host': 'host.invalid', 'username': 'reader', 'port': 22})
    sid = remote['id']
    with pytest.raises(SourceError, match='指纹'):
        service.start(sid, 'scan')
    service.profiles[sid]['candidate_keys'] = {'SHA256:synthetic': 'ssh-ed25519 c3ludGhldGlj'}
    service.confirm(sid, 1, 'SHA256:synthetic')
    assert 'host_key' not in service.get(sid)
    assert service.get(sid)['fingerprint'] == 'SHA256:synthetic'
    with pytest.raises(SourceError):
        service.confirm(sid, 1, 'SHA256:unknown')
    profile = service.profiles[sid]
    service._commit(sid, profile, 'probe', {}, {'keys': {'SHA256:changed': 'ssh-ed25519 Y2hhbmdlZA=='}})
    assert service.get(sid)['connection'] == 'host_key_changed'


def test_mounted_copy_rejects_changed_file(service, tmp_path):
    root = tmp_path / 'share'
    root.mkdir()
    path = root / 'a.xml'
    path.write_text('before', encoding="utf-8")
    adapter = Mounted({'root': str(root)})
    entry = adapter.entries(lambda _: None)[0]
    path.write_text('after', encoding="utf-8")
    with pytest.raises(SourceError, match='版本'):
        adapter.copy(entry, tmp_path / 'copy.part', lambda _: None)


def test_source_http_origin_limits_no_monitor_switch_or_local_preview_escape(tmp_path):
    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app
    app = create_app(tmp_path / 'app')
    with TestClient(app) as client:
        active = app.state.invoice_hub.active_profile.id
        service = app.state.server_sources
        root = tmp_path / 'share'
        root.mkdir()
        (root / 'a.xml').write_text(_sample_xml(), encoding="utf-8")
        body = {'protocol': 'mounted', 'root': str(root), 'name': '合成共享'}
        assert client.post('/api/v1/sources', json=body, headers={'Origin': 'https://evil.invalid'}).status_code == 403
        assert client.post('/api/v1/sources', json={**body, 'password': 'not-accepted'}).status_code == 422
        sid = client.post('/api/v1/sources', json=body).json()['source']['id']
        service.start(sid, 'scan')
        wait(service, sid)
        entry = service.entries(sid)['items'][0]
        service.start(sid, 'download', entry_id=entry['id'])
        assert wait(service, sid)['sync'] == 'idle'
        preview = client.post(f'/api/v1/sources/{sid}/previews', json={'entry_id': entry['id']}).json()
        assert client.get(f"/api/v1/sources/{sid}/previews/{preview['job_id']}/text").status_code == 200
        assert client.get(f"/api/v1/invoices/preview-jobs/{preview['job_id']}/files/1/text").status_code == 404
        assert client.get(f'/api/v1/sources/{sid}/entries?parent_id=../../').status_code == 404
        assert client.get('/api/v1/sources').headers['cache-control'] == 'private, no-store'
        assert app.state.invoice_hub.active_profile.id == active
        assert client.delete(f"/api/v1/sources/{sid}/previews/{preview['job_id']}").status_code == 200
        assert client.delete(f'/api/v1/sources/{sid}/cache').status_code == 200
        assert client.delete(f'/api/v1/sources/{sid}?revision=1').status_code == 200
        assert (root / 'a.xml').exists()


def test_scoped_summary_filters_sort_selection_and_batch_preview(service, tmp_path):
    root = tmp_path / 'share'
    sid = source(service, root)
    (root / '项目A/发票').mkdir(parents=True)
    (root / '项目B').mkdir(parents=True)
    xml_1 = _sample_xml()
    xml_2 = (
        _sample_xml()
        .replace('25322000000043426430', '25322000000043426431')
        .replace('2026-05-23', '2026-08-15')
        .replace('示例销售方有限公司', '乙材料供应有限公司')
    )
    (root / '项目A/发票/inv1.xml').write_text(xml_1, encoding='utf-8')
    (root / '项目A/发票/inv2.xml').write_text(xml_2, encoding='utf-8')
    # macOS AppleDouble sidecar must be skipped during invoice summary, and a broken non-invoice PDF
    # must not discard the valid header summary of the folder.
    (root / '项目A/发票/._inv1.pdf').write_bytes(b'appledouble')
    (root / '项目A/发票/说明文件.pdf').write_bytes(b'not-a-valid-pdf')
    (root / '项目B/other.xml').write_text(xml_2, encoding='utf-8')

    service.start(sid, 'scan')
    assert wait(service, sid)['connection'] == 'online'
    proj_a = next(item for item in service.entries(sid)['items'] if item['name'] == '项目A')
    proj_b = next(item for item in service.entries(sid)['items'] if item['name'] == '项目B')
    inv_dir = next(item for item in service.entries(sid, proj_a['id'])['items'] if item['name'] == '发票')

    # Summarize ONLY 项目A/发票; 项目B remains unsummarized and untouched.
    service.start(sid, 'summary', parent_id=inv_dir['id'])
    done = wait(service, sid)
    assert done['sync'] == 'idle', done
    assert service.summary(sid, proj_b['id'])['available'] is False

    scoped = service.summary(sid, inv_dir['id'], page=1, page_size=50, date_sort='desc')
    assert scoped['available'] is True
    assert scoped['total_count'] == 3  # inv1.xml, inv2.xml, 说明文件.pdf (._inv1.pdf skipped)
    assert scoped['invoice_stats']['all']['total'] == 3
    assert scoped['invoice_stats']['all']['recognized'] == 2
    assert scoped['invoice_stats']['all']['needs_review'] == 1
    assert scoped['items'][0]['invoice_date'] == '2026-08-15'
    assert scoped['items'][1]['invoice_date'] == '2026-05-23'

    filtered = service.summary(sid, inv_dir['id'], keyword='乙材料', file_ext='.xml', status='已识别')
    assert filtered['count'] == 1
    assert filtered['invoice_stats']['filtered']['total'] == 1
    assert filtered['invoice_stats']['all']['total'] == 3

    # Selection summary deduplicates families and validates summary generation.
    entry_ids = [item['entry_id'] for item in scoped['items'] if item['file_format'] == 'XML']
    sel = service.selection_summary(sid, entry_ids=entry_ids, parent_id=inv_dir['id'], generation=scoped['generation'])
    assert sel['selection']['invoice_count'] == 2
    assert sel['totals']['total_with_tax']['valid_invoice_count'] == 2
    with pytest.raises(SourceError, match='代际'):
        service.selection_summary(sid, entry_ids=entry_ids, parent_id=inv_dir['id'], generation='0' * 32)

    # Batch multi-file preview and keep-alive work on cached source files.
    preview = service.preview(sid, entry_ids=entry_ids)
    assert preview['record_count'] == 2 and len(preview['files']) == 2
    assert 'Invoice' in service.preview_content(sid, preview['job_id'], file_number=2)
    assert service.keep_alive_preview(sid, preview['job_id'])['ok'] is True
    service.release_preview(sid, preview['job_id'])


def test_batch_download_and_mounted_shares_http_routes(tmp_path):
    from fastapi.testclient import TestClient

    from invoice_hub.api.app import create_app

    app = create_app(tmp_path / 'app')
    with TestClient(app) as client:
        shares = client.get('/api/v1/sources/mounted-shares')
        assert shares.status_code == 200
        assert shares.headers['cache-control'] == 'private, no-store'
        assert isinstance(shares.json()['shares'], list)

        root = tmp_path / 'share'
        root.mkdir()
        (root / 'a.xml').write_text(_sample_xml(), encoding='utf-8')
        (root / 'b.xml').write_text(_sample_xml().replace('25322000000043426430', '25322000000043426439'), encoding='utf-8')
        import fitz

        pdf_doc = fitz.open()
        pdf_page = pdf_doc.new_page(width=595, height=400)
        pdf_page.insert_text((36, 72), 'Server PDF Selectable 1130.00', fontsize=12)
        pdf_doc.save(root / 'c.pdf')
        pdf_doc.close()
        sid = client.post('/api/v1/sources', json={'protocol': 'mounted', 'root': str(root), 'name': '合成批量'}).json()['source']['id']
        service = app.state.server_sources
        service.start(sid, 'scan')
        wait(service, sid)
        entries = service.entries(sid)['items']
        ids = [item['id'] for item in entries]
        pdf_index = next(idx for idx, item in enumerate(entries, start=1) if item['name'] == 'c.pdf')
        xml_index = next(idx for idx, item in enumerate(entries, start=1) if item['name'] == 'b.xml')

        res = client.post(f'/api/v1/sources/{sid}/tasks', json={'kind': 'download', 'entry_ids': ids})
        assert res.status_code == 200
        assert wait(service, sid)['sync'] == 'idle'

        prev = client.post(f'/api/v1/sources/{sid}/previews', json={'entry_ids': ids})
        assert prev.status_code == 200
        payload = prev.json()
        assert payload['record_count'] == 3
        assert client.get(f"/api/v1/sources/{sid}/previews/{payload['job_id']}/files/{xml_index}/text").status_code == 200
        layer_res = client.get(f"/api/v1/sources/{sid}/previews/{payload['job_id']}/files/{pdf_index}/pages/1/layer")
        assert layer_res.status_code == 200
        assert layer_res.headers['cache-control'] == 'private, no-store'
        assert any('1130.00' in word[4] for word in layer_res.json()['words'])
        assert client.post(f"/api/v1/sources/{sid}/previews/{payload['job_id']}/keep-alive").status_code == 200
        assert client.delete(f"/api/v1/sources/{sid}/previews/{payload['job_id']}").status_code == 200


def test_server_source_ofd_error_omits_system_open_and_preserves_batch_siblings(tmp_path):
    from invoice_hub.services.ofd_rendering import OFDRenderer
    from ofd_preview_fixture import write_ofd

    previews = FilePreviewService()
    previews._ofd_renderer = OFDRenderer(tmp_path / 'missing-ofd-component')
    service = SourceService(
        tmp_path / 'private',
        previews=previews,
        companies=SimpleNamespace(get_company=lambda _: {'company': {'name': '合成', 'taxpayer_periods': []}}),
    )
    try:
        root = tmp_path / 'share'
        sid = source(service, root)
        write_ofd(root / 'a.ofd')
        (root / 'b.xml').write_text(_sample_xml(), encoding='utf-8')
        service.start(sid, 'scan')
        assert wait(service, sid)['connection'] == 'online'
        entries = {item['name']: item['id'] for item in service.entries(sid)['items']}
        service.start(sid, 'download', entry_ids=[entries['a.ofd'], entries['b.xml']])
        assert wait(service, sid)['sync'] == 'idle'
        preview = service.preview(sid, entry_ids=[entries['a.ofd'], entries['b.xml']])
        ofd_file, xml_file = preview['files']
        assert ofd_file['preview_type'] == 'error'
        assert 'OFD 预览组件' in ofd_file['reason']
        assert '系统打开' not in ofd_file['reason']
        assert xml_file['preview_type'] == 'text'
        assert 'Invoice' in service.preview_content(sid, preview['job_id'], file_number=2)
        service.release_preview(sid, preview['job_id'])
    finally:
        service.close()


def test_sftp_add_normalizes_trailing_slash_and_rejects_non_canonical_paths(service):
    added = service.add({
        'protocol': 'sftp',
        'name': '远端SFTP',
        'host': ' files.example.test ',
        'port': 2222,
        'username': ' reader ',
        'root': '/invoices/2026/',
    })
    assert added['root'] == '/invoices/2026'
    assert added['host'] == 'files.example.test'
    assert added['username'] == 'reader'

    root_slash = service.add({
        'protocol': 'sftp',
        'name': '根目录',
        'host': 'files.example.test',
        'port': 22,
        'username': 'reader',
        'root': '/',
    })
    assert root_slash['root'] == '/'

    for bad_root in ('/invoices//2026', '/invoices/../secret', 'invoices/2026'):
        with pytest.raises(SourceError, match='规范绝对路径'):
            service.add({
                'protocol': 'sftp',
                'name': '非法路径',
                'host': 'files.example.test',
                'port': 22,
                'username': 'reader',
                'root': bad_root,
            })
