from __future__ import annotations

import json
import marshal
import os
import shutil
import sys
import zipfile
from pathlib import Path, PureWindowsPath

import pytest
from scripts.dev import (
    tauri_alpha_release as alpha,
)
from scripts.dev import (
    tauri_public_preview as preview,
)
from scripts.dev import (
    tauri_windows_portable as portable,
)
from scripts.dev import (
    verify_tauri_alpha as verify_alpha,
)
from scripts.dev import (
    verify_tauri_public_preview as verify_preview,
)

from invoice_hub.release.content_scan import (
    ReleaseContentError,
    main,
    release_build_env,
    scan_release_binaries,
    scan_release_binary_paths,
    scan_release_text,
)
from invoice_hub.release.runtime_manifest import runtime_tree_sha256

ROOT = Path(__file__).resolve().parents[1]
# Assemble host-path samples so release scans of the source archive stay clean.
MAC_HOME = "/" + "Users/alice"
WIN_HOME = "C:" + r"\Users\devname"
CLEAN = (
    b"/cargo/registry/src/lib.rs /rustup/lib /workspace/main.rs /staging/data /home/"
    + b"builder/src"
)
MACH = b"\xcf\xfa\xed\xfe"


def test_encoded_flags_keep_spaces_and_precedence(tmp_path: Path) -> None:
    root = tmp_path / "本地文件" / "Invoice Hub"
    stage = root / ".alpha-staging"
    env = {
        "HOME": str(tmp_path),
        "CARGO_HOME": str(tmp_path / "Cargo Cache"),
        "RUSTUP_HOME": str(tmp_path / "工具 链"),
        "CARGO_ENCODED_RUSTFLAGS": "-C\x1flink-arg=two words",
        "RUSTFLAGS": "--ignored-by-cargo",
    }
    result = release_build_env(root, stage, env=env)
    assert "RUSTFLAGS" not in result and "RUSTFLAGS" in env
    flags = result["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
    assert flags[:2] == ["-C", "link-arg=two words"]
    assert "--ignored-by-cargo" not in flags
    assert f"--remap-path-prefix={env['CARGO_HOME']}=/cargo" in flags
    assert f"--remap-path-prefix={env['RUSTUP_HOME']}=/rustup" in flags
    assert (
        flags.index(f"--remap-path-prefix={tmp_path}=/home/builder")
        < flags.index(f"--remap-path-prefix={root}=/workspace")
        < flags.index(f"--remap-path-prefix={stage}=/staging")
    )


def test_windows_paths_and_plain_flags() -> None:
    root = PureWindowsPath(WIN_HOME) / "开发 文件"
    stage = root / ".windows-portable-staging"
    env = {"USERPROFILE": WIN_HOME, "RUSTFLAGS": "  -C  opt-level=2  "}
    result = release_build_env(Path(str(root)), Path(str(stage)), env=env)
    flags = result["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
    assert "RUSTFLAGS" not in result
    assert flags[:2] == ["-C", "opt-level=2"]
    for source, dest in [
        (root.parent, "home/builder"),
        (root, "workspace"),
        (stage, "staging"),
        (root.parent / ".cargo", "cargo"),
        (root.parent / ".rustup", "rustup"),
    ]:
        assert f"--remap-path-prefix={source}=/{dest}" in flags
        assert f"--remap-path-prefix={source.as_posix()}=/{dest}" in flags


@pytest.mark.skipif(os.name == "nt", reason="POSIX checkout alias")
def test_raw_and_resolved_aliases(tmp_path: Path) -> None:
    alias = tmp_path / "工作 目录"
    alias.symlink_to(tmp_path, target_is_directory=True)
    for root in [alias, Path("/tmp/Example Repo"), Path("/private/tmp/Example Repo")]:
        stage = root / ".alpha-staging"
        flags = release_build_env(root, stage)["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
        for path, dest in [(root, "workspace"), (stage, "staging")]:
            assert f"--remap-path-prefix={path}=/{dest}" in flags
            assert f"--remap-path-prefix={path.resolve()}=/{dest}" in flags
            if sys.platform == "darwin":
                assert (
                    f"--remap-path-prefix={str(path).removeprefix('/private')}=/{dest}"
                    in flags
                )


def test_builders_use_shared_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUSTFLAGS", "-C opt-level=s")
    monkeypatch.delenv("CARGO_ENCODED_RUSTFLAGS", raising=False)
    shared = preview._alpha_module()
    preview._configure_shared_stager(shared)
    for builder in (alpha, shared, portable):
        _, env = builder.build_command(ROOT, Path(sys.executable), "a" * 64)
        assert "RUSTFLAGS" not in env
        assert env["INVOICE_HUB_BUNDLE_MANIFEST_SHA256"] == "a" * 64
        flags = env["CARGO_ENCODED_RUSTFLAGS"].split("\x1f")
        assert flags[:2] == ["-C", "opt-level=s"]
        assert (
            f"--remap-path-prefix={ROOT / builder.STAGING_RELATIVE_PATH}=/staging"
            in flags
        )


def test_windows_cli_preserves_json_flag_boundaries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stage = tmp_path / "目录 with spaces"
    assert main(["--root", str(tmp_path), "--cargo-staging", str(stage)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == release_build_env(tmp_path, stage)["CARGO_ENCODED_RUSTFLAGS"]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16le"])
@pytest.mark.parametrize(
    "path",
    [
        MAC_HOME + "/.cargo/registry/src/lib.rs",
        WIN_HOME + r"\.rustup\src",
        WIN_HOME.replace("\\", "/") + "/work",
        "/" + "home/名字 with spaces/lib.rs",
        ".public-preview-staging",
        ".alpha-staging",
        ".windows-portable-staging",
        ".windows-preview-staging",
    ],
)
def test_detect_host_bytes_without_echoing_them(path: str, encoding: str) -> None:
    with pytest.raises(ReleaseContentError, match="InvoiceHub.exe") as caught:
        scan_release_binary_paths("InvoiceHub.exe", b"MZ\x00" + path.encode(encoding))
    assert path not in str(caught.value)


def test_clean_remaps_and_optional_private_markers() -> None:
    scan_release_binary_paths("invoicehub-desktop", MACH + CLEAN)
    scan_release_binary_paths("InvoiceHub.exe", b"MZ" + CLEAN)
    scan_release_binary_paths("InvoiceHub.exe", CLEAN.decode().encode("utf-16le"))
    with pytest.raises(ReleaseContentError):
        scan_release_binary_paths(
            "InvoiceHub.exe", b"MZprivate-user", extra_forbidden=[b"private-user"]
        )
    scan_release_text("InvoiceHub.exe", MAC_HOME.encode() + b"/x")


@pytest.mark.parametrize(
    "leaf",
    ["pip/_vendor/distlib/w64.exe", "pydantic_core/core.pyd", "vendor/native.so"],
)
def test_wheels_allow_only_unrelated_builder_paths(
    tmp_path: Path, leaf: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    wheel = tmp_path / "python/Lib/site-packages" / leaf
    wheel.parent.mkdir(parents=True)
    upstream = ("C:" + r"\Users\wheel-builder\src").encode()
    wheel.write_bytes(upstream)
    assert scan_release_binaries(tmp_path) == 1
    monkeypatch.setenv("USERPROFILE", WIN_HOME)
    for data in [
        (WIN_HOME + r"\project").encode("utf-16le"),
        b".alpha-staging",
        str(ROOT).encode(),
    ]:
        wheel.write_bytes(data)
        with pytest.raises(ReleaseContentError):
            scan_release_binary_paths(wheel.relative_to(tmp_path).as_posix(), data)
        with pytest.raises(ReleaseContentError):
            scan_release_binaries(tmp_path)
    for name in ["InvoiceHub.exe", "copyreg.PYC", "copyreg.pyo"]:
        with pytest.raises(ReleaseContentError):
            scan_release_binary_paths("python/Lib/site-packages/" + name, upstream)


def test_staging_removes_inherited_caches_without_changing_input_or_hash(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    cache = source / "lib/__pycache__/copyreg.cpython-314.pyc"
    cache.parent.mkdir(parents=True)
    cache.write_bytes(marshal.dumps(compile("pass", MAC_HOME + "/copyreg.py", "exec")))
    (source / "legacy.pyo").write_bytes(b"x")
    (source / "lib/copyreg.py").write_bytes(b"pass")
    staged = tmp_path / "payload/python"
    shutil.copytree(source, staged, ignore=alpha._ignore_bytecode)
    assert cache.is_file()
    assert runtime_tree_sha256(source) == runtime_tree_sha256(staged)
    assert not (staged / "lib/__pycache__").exists()
    assert not (staged / "legacy.pyo").exists()
    alpha._check_product(staged.parent)
    (staged / "legacy.PYC").write_bytes(b"clean")
    with pytest.raises(alpha.AlphaReleaseError, match="bytecode"):
        alpha._check_product(staged.parent)


def test_app_verifiers_check_machine_code_and_bytecode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = tmp_path / "InvoiceHub.app"
    resources = app / "Contents/Resources"
    runtime = resources / "python/lib"
    runtime.mkdir(parents=True)
    host = app / "Contents/MacOS/invoicehub-desktop"
    host.parent.mkdir()
    host.write_bytes(MACH + CLEAN)
    (resources / verify_preview.HOST_NAME).write_text(
        json.dumps(
            {
                "profile": "release",
                "updater": {"enabled": False},
                "expected_identity": {
                    "package_id": verify_preview.PACKAGE_ID,
                    "package_type": "preview-dmg",
                },
            }
        )
    )
    monkeypatch.setattr(verify_preview, "_verify_ofd_component", lambda _: None)
    verify_preview._verify_app_layout(app)
    for target, data in [
        (host, MACH + MAC_HOME.encode() + b"/.cargo/registry/"),
        (
            runtime / "copyreg.pyc",
            marshal.dumps(compile("pass", MAC_HOME + "/copyreg.py", "exec")),
        ),
        (runtime / "clean.pyo", b"clean"),
    ]:
        target.write_bytes(data)
        with pytest.raises(
            verify_preview.PublicPreviewVerificationError, match=target.name
        ):
            verify_preview._verify_app_layout(app)
        with pytest.raises(verify_alpha.AlphaVerificationError, match=target.name):
            verify_alpha._verify_app_layout(app, None)
        target.unlink()
        host.write_bytes(MACH + CLEAN)


@pytest.mark.parametrize(
    "name,data",
    [
        ("InvoiceHub.exe", b"MZ" + WIN_HOME.encode() + b"\\src"),
        ("python/lib/site-packages/foo.PYC", b"clean"),
        ("python/lib/test.pyo", MAC_HOME.encode() + b"/src"),
        ("python/lib/__PyCache__/", b""),
    ],
)
def test_windows_zip_gate_precedes_runtime_execution(
    tmp_path: Path, name: str, data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "test.zip"
    monkeypatch.setattr(portable, "_verify_package", lambda *a, **kw: {"ok": True})
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("InvoiceHub.exe", b"MZ" + CLEAN)
    assert portable.verify_tauri_windows_portable(archive, execute_runtime_probe=True)[
        "ok"
    ]
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr(name, data)
    with pytest.raises(portable.TauriWindowsPortableError):
        portable.verify_tauri_windows_portable(archive, execute_runtime_probe=True)


def test_release_scripts_keep_bytecode_disabled_through_manifest_and_verify() -> None:
    prepare = (
        ROOT / "macos/InvoiceHubMac/script/prepare_release_runtime.sh"
    ).read_text()
    assert "export PYTHONDONTWRITEBYTECODE=1" in prepare
    for line in prepare.splitlines():
        if '"$PYTHON" -' in line:
            assert " -B " in line
    assert "pip install --no-compile" in prepare
    assert (
        prepare.index("-iname '*.pyc'")
        < prepare.index("runtime_manifest write")
        < prepare.index("CACHE=")
    )
    verify = (ROOT / "scripts/dev/verify_windows_portable.ps1").read_text()
    assert verify.index("--binary --root $archivePath") < verify.index(
        "invoice_hub.release.verify_portable"
    )
    workflow = (ROOT / ".github/workflows/windows-public-preview.yml").read_text()
    assert (
        workflow.index("--cargo-staging")
        < workflow.index("CARGO_ENCODED_RUSTFLAGS")
        < workflow.index("tauri build")
    )
    assert workflow.index("--binary --root $exe") < workflow.index(
        "Sign the application executable"
    )


def test_native_magic_without_known_file_name(tmp_path: Path) -> None:
    for header in (MACH, b"MZ"):
        (tmp_path / "renamed").write_bytes(header + MAC_HOME.encode() + b"/project")
        with pytest.raises(ReleaseContentError, match="renamed"):
            scan_release_binaries(tmp_path)


@pytest.mark.parametrize(
    "member,data",
    [
        ("InvoiceHub.exe", b"MZ" + WIN_HOME.encode() + b"\\src"),
        ("python/legacy.pyc", b"clean"),
        ("python/lib/__pycache__/", b""),
    ],
)
def test_core_windows_verifier_blocks_privacy_violations_before_extract(
    tmp_path: Path, member: str, data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    from invoice_hub.release import verify_tauri_windows_portable as core_verifier

    archive = tmp_path / core_verifier.ARCHIVE_NAME
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr(member, data)
    monkeypatch.setattr(core_verifier, "_read_zip", lambda _: {})
    monkeypatch.setattr(core_verifier, "_verify_file_manifest", lambda _: None)
    extracted = []
    monkeypatch.setattr(
        zipfile.ZipFile,
        "extractall",
        lambda self, *args, **kwargs: extracted.append(args),
    )
    with pytest.raises(core_verifier.TauriWindowsPortableVerificationError):
        core_verifier.verify_tauri_windows_portable(archive, execute_runtime_probe=True)
    assert extracted == []


def test_public_ci_runner_home_requires_github_actions_and_record_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import hashlib

    runner_home = "C:" + r"\Users\runneradmin"
    monkeypatch.setenv("USERPROFILE", runner_home)
    monkeypatch.setenv("CARGO_HOME", runner_home + r"\.cargo")
    wheel_bytes = (
        b"MZ"
        + (runner_home + r"\.cargo\registry\src\index.crates.io\aho-corasick").encode()
    )
    digest_b64 = (
        base64.urlsafe_b64encode(hashlib.sha256(wheel_bytes).digest())
        .decode("ascii")
        .rstrip("=")
    )
    site_packages = tmp_path / "python/Lib/site-packages"
    wheel = site_packages / "pydantic_core/_pydantic_core.pyd"
    wheel.parent.mkdir(parents=True)
    wheel.write_bytes(wheel_bytes)
    record = site_packages / "pydantic_core-2.46.4.dist-info/RECORD"
    record.parent.mkdir(parents=True)
    record.write_text(
        f"pydantic_core/_pydantic_core.pyd,sha256={digest_b64},{len(wheel_bytes)}\n",
        encoding="utf-8",
    )

    # Outside confirmed GitHub Actions, even a personal account named runner/runneradmin is rejected.
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ReleaseContentError, match="_pydantic_core.pyd"):
        scan_release_binaries(tmp_path)

    # Inside confirmed GitHub Actions with matching RECORD SHA-256, locked wheel passes.
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert scan_release_binaries(tmp_path) == 1

    # Tampering the wheel breaks RECORD SHA-256 provenance and fails immediately.
    wheel.write_bytes(wheel_bytes + b"tampered")
    with pytest.raises(ReleaseContentError, match="_pydantic_core.pyd"):
        scan_release_binaries(tmp_path)
    wheel.write_bytes(wheel_bytes)

    # Unproven binaries outside RECORD (e.g. python/custom.pyd) are rejected even in CI.
    custom = tmp_path / "python/custom.pyd"
    custom.write_bytes(wheel_bytes)
    with pytest.raises(ReleaseContentError, match="custom.pyd"):
        scan_release_binaries(tmp_path)
    custom.unlink()

    # Our compiled host executable must still reject runneradmin paths with zero tolerance.
    with pytest.raises(ReleaseContentError, match="InvoiceHub.exe"):
        scan_release_binary_paths("InvoiceHub.exe", wheel_bytes)

    # Staging markers remain forbidden even with a matching RECORD entry in CI.
    staged_bytes = b"MZ" + b".windows-portable-staging"
    staged_b64 = (
        base64.urlsafe_b64encode(hashlib.sha256(staged_bytes).digest())
        .decode("ascii")
        .rstrip("=")
    )
    wheel.write_bytes(staged_bytes)
    record.write_text(
        f"pydantic_core/_pydantic_core.pyd,sha256={staged_b64},{len(staged_bytes)}\n",
        encoding="utf-8",
    )
    with pytest.raises(ReleaseContentError, match="_pydantic_core.pyd"):
        scan_release_binaries(tmp_path)


def test_nested_python_archives_block_bytecode_in_trees_and_zips(
    tmp_path: Path,
) -> None:
    import io

    egg_buf = io.BytesIO()
    with zipfile.ZipFile(egg_buf, "w", zipfile.ZIP_DEFLATED) as egg:
        egg.writestr("example/__pycache__/__init__.cpython-36.pyc", b"pyc")
    egg_bytes = egg_buf.getvalue()

    tree = tmp_path / "tree"
    nested_egg = tree / "python/Lib/test/example-21.12-py3.6.egg"
    nested_egg.parent.mkdir(parents=True)
    nested_egg.write_bytes(egg_bytes)
    with pytest.raises(ReleaseContentError, match="example-21.12-py3.6.egg"):
        scan_release_binaries(tree)

    outer_zip = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer_zip, "w", zipfile.ZIP_DEFLATED) as outer:
        outer.writestr("python/Lib/test/example-21.12-py3.6.egg", egg_bytes)
    with pytest.raises(ReleaseContentError, match="example-21.12-py3.6.egg"):
        scan_release_binaries(outer_zip)


@pytest.mark.parametrize("ext", [".zip", ".egg", ".whl"])
def test_nested_python_archive_depth_limit_fails_closed(
    tmp_path: Path, ext: str
) -> None:
    import io

    payload = b"pyc"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as inner:
        inner.writestr("pkg/__pycache__/mod.cpython-314.pyc", payload)
    blob = buf.getvalue()
    # Wrap into 5 nested layers so depth exceeds _MAX_NESTED_ARCHIVE_DEPTH (4).
    for level in range(4, 0, -1):
        wrapper = io.BytesIO()
        with zipfile.ZipFile(wrapper, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"layer{level}{ext}", blob)
        blob = wrapper.getvalue()

    tree = tmp_path / f"deep-{ext.lstrip('.')}"
    target = tree / f"python/Lib/layer0{ext}"
    target.parent.mkdir(parents=True)
    target.write_bytes(blob)
    with pytest.raises(ReleaseContentError, match="depth limit exceeded"):
        scan_release_binaries(tree)
