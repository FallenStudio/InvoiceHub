from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO, Literal, Mapping, Sequence

TEXT_SUFFIXES = {
    ".bat",
    ".cfg",
    ".css",
    ".csv",
    ".html",
    ".in",
    ".ini",
    ".js",
    ".json",
    ".lock",
    ".md",
    ".plist",
    ".ps1",
    ".psm1",
    ".py",
    ".pyi",
    ".resolved",
    ".rst",
    ".sh",
    ".swift",
    ".toml",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}
TEXT_FILENAMES = {"dockerfile", "license", "makefile"}
HIGH_CONFIDENCE_SECRET_PATTERNS = (
    re.compile(rb"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(rb"-----BEGIN " + rb"(?:RSA |EC |OPENSSH )?" + rb"PRIVATE KEY-----"),
)
PROJECT_SECRET_PATTERNS = (
    *HIGH_CONFIDENCE_SECRET_PATTERNS,
    re.compile(rb"(?i)(?:password|passwd|api[_-]?key|access[_-]?token)\s*[:=]\s*['\"][^'\"\r\n]{8,}"),
)
LOCAL_PATH_PATTERNS = (
    re.compile(rb"[A-Za-z]:\\Users\\[A-Za-z0-9._-]{1,80}\\"),
    re.compile(rb"/" + rb"Users/[A-Za-z0-9._-]{1,80}/"),
    re.compile(rb"/" + rb"home/[A-Za-z0-9._-]{1,80}/"),
)


class ReleaseContentError(ValueError):
    pass


ScanScope = Literal["project", "dependency"]


def _is_scannable_text(name: str) -> bool:
    path = PurePosixPath(name)
    return path.suffix.casefold() in TEXT_SUFFIXES or path.name.casefold() in TEXT_FILENAMES


def scan_release_text(name: str, content: bytes, *, scope: ScanScope = "project") -> None:
    if scope not in {"project", "dependency"}:
        raise ValueError(f"unknown release content scan scope: {scope}")
    if not _is_scannable_text(name):
        return
    secret_patterns = PROJECT_SECRET_PATTERNS if scope == "project" else HIGH_CONFIDENCE_SECRET_PATTERNS
    for pattern in secret_patterns:
        if pattern.search(content):
            raise ReleaseContentError(f"possible secret found in {name}")
    if scope == "project":
        for pattern in LOCAL_PATH_PATTERNS:
            if pattern.search(content):
                raise ReleaseContentError(f"possible local absolute path found in {name}")


def _normalize_dependency_prefix(value: str) -> PurePosixPath:
    normalized = value.strip().strip("/")
    path = PurePosixPath(normalized)
    if not normalized or "\\" in normalized or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"invalid dependency prefix: {value!r}")
    return path


def scan_release_tree(root: Path, *, dependency_prefixes: Sequence[str] = ()) -> int:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ReleaseContentError(f"release scan root is not a directory: {root}")
    prefixes = tuple(_normalize_dependency_prefix(value) for value in dependency_prefixes)
    scanned = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = PurePosixPath(path.relative_to(root).as_posix())
        dependency = any(relative == prefix or relative.is_relative_to(prefix) for prefix in prefixes)
        if _is_scannable_text(relative.as_posix()):
            scanned += 1
        scan_release_text(relative.as_posix(), path.read_bytes(), scope="dependency" if dependency else "project")
    return scanned


def _path_aliases(value: str) -> set[str]:
    # Cargo and rustc may disagree on the spelling of a symlinked checkout.
    if PureWindowsPath(value).drive:
        paths = {str(PureWindowsPath(value))}
        if os.name == "nt":
            paths.add(str(Path(value).resolve()))
        return paths | {path.replace("\\", "/") for path in paths}
    path = Path(value).absolute()
    paths = {str(path), str(path.resolve())}
    for prefix in ("/tmp", "/var"):
        if str(path).startswith("/private" + prefix + "/"):
            paths.add(str(path).removeprefix("/private"))
    return paths


def _home_paths(env: Mapping[str, str]) -> set[str]:
    return {
        value
        for value in (env.get("HOME"), env.get("USERPROFILE"), str(Path.home()))
        if value
    }


def release_build_env(
    root: Path,
    staging: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return a child environment with one encoded argument per rustc flag."""
    result = dict(os.environ if env is None else env)
    plain = result.pop("RUSTFLAGS", "")
    encoded = result.get("CARGO_ENCODED_RUSTFLAGS", "")
    # Match Cargo's precedence and whitespace splitting. Never split encoded
    # arguments (including paths with spaces) on anything but unit separator.
    flags = encoded.split("\x1f") if encoded else plain.split()
    mappings: dict[str, str] = {}

    def add(value: str, destination: str) -> None:
        for alias in _path_aliases(value):
            if "\x1f" in alias:
                raise ValueError("unit separator in release build path")
            mappings[alias] = destination

    homes = _home_paths(result)
    for home in homes:
        add(home, "/home/builder")
    for key, directory in (("CARGO_HOME", "cargo"), ("RUSTUP_HOME", "rustup")):
        if value := result.get(key):
            add(value, "/" + directory)
        else:
            for home in homes:
                add(f"{home}/.{directory}", "/" + directory)
    add(str(root), "/workspace")
    add(str(staging), "/staging")
    # rustc uses the last matching prefix. Staging is nested under the repo,
    # which can itself live under HOME, as can both toolchain directories.
    for source in sorted(mappings, key=lambda path: (len(path), path)):
        flags.append(f"--remap-path-prefix={source}={mappings[source]}")
    result["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags)
    result["PYTHONDONTWRITEBYTECODE"] = "1"
    return result


_STAGING_MARKERS = (
    b".public-preview-staging",
    b".alpha-staging",
    b".windows-portable-staging",
    b".windows-preview-staging",
)
_USER_PATH = re.compile(rb"/(?:users/|home/(?!builder/))[^/\x00-\x1f]{1,1024}/")
# A UTF-16 username may contain control-valued bytes inside non-ASCII
# code units. Match pairs even when the path starts at an odd file offset.
_WIDE_USER_PATH = re.compile(
    rb"/\0(?:u\0s\0e\0r\0s\0/\0|h\0o\0m\0e\0/\0(?!b\0u\0i\0l\0d\0e\0r\0/\0))"
    rb"(?:(?![/\x00-\x1f]\0)..){1,512}/\0",
    re.DOTALL,
)
_BYTECODE = (".pyc", ".pyo")
_NATIVE = (".exe", ".dll", ".pyd", ".so", ".dylib")
_NESTED_ARCHIVES = (".zip", ".egg", ".whl")
_MAX_NESTED_ARCHIVE_DEPTH = 4
_MAGIC = (
    b"MZ",
    b"\xfe\xed\xfa\xce",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xca\xfe\xba\xbf",
)


_PUBLIC_CI_RUNNER_USERS = {"runner", "runneradmin"}


def _is_confirmed_github_actions() -> bool:
    return os.environ.get("GITHUB_ACTIONS", "").casefold() == "true"


def _is_public_ci_runner_path(value: str) -> bool:
    normalized = value.replace("\\", "/").rstrip("/").casefold()
    parts = [part for part in normalized.split("/") if part]
    for idx, part in enumerate(parts):
        if part in {"users", "home"} and idx + 1 < len(parts):
            user = parts[idx + 1]
            tail = parts[idx + 2 :]
            return user in _PUBLIC_CI_RUNNER_USERS and (
                not tail or (len(tail) == 1 and tail[0] in {".cargo", ".rustup"})
            )
    return False


def _parse_wheel_record(record_name: str, text: str) -> dict[str, bytes]:
    normalized = record_name.replace("\\", "/").lstrip("/")
    path = PurePosixPath(normalized)
    parts_lower = [part.casefold() for part in path.parts]
    if (
        len(parts_lower) < 3
        or parts_lower[-1] != "record"
        or not parts_lower[-2].endswith(".dist-info")
        or parts_lower[-3] != "site-packages"
    ):
        return {}
    site_prefix = list(parts_lower[:-2])
    digests: dict[str, bytes] = {}
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        return {}
    for row in rows:
        if len(row) < 2 or not row[0] or not row[1].startswith("sha256="):
            continue
        raw_rel = row[0].replace("\\", "/")
        rel = PurePosixPath(raw_rel)
        if rel.is_absolute() or re.match(r"^[A-Za-z]:", raw_rel):
            continue
        resolved = list(site_prefix)
        escaped = False
        for part in rel.parts:
            if part in {"", "."}:
                continue
            if part == "..":
                if len(resolved) <= len(site_prefix):
                    escaped = True
                    break
                resolved.pop()
            else:
                resolved.append(part.casefold())
        if escaped:
            continue
        encoded_hash = row[1].removeprefix("sha256=")
        try:
            raw_digest = base64.urlsafe_b64decode(
                encoded_hash + "=" * (-len(encoded_hash) % 4)
            )
        except (ValueError, TypeError):
            continue
        if len(raw_digest) == 32:
            digests["/".join(resolved)] = raw_digest
    return digests


def _collect_verified_wheel_digests(root: Path) -> dict[str, bytes]:
    digests: dict[str, bytes] = {}
    if root.is_file() and root.suffix.casefold() == ".zip":
        with zipfile.ZipFile(root) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                lower = info.filename.replace("\\", "/").casefold()
                if "/site-packages/" in f"/{lower}" and lower.endswith(".dist-info/record"):
                    try:
                        text = archive.read(info).decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    digests.update(_parse_wheel_record(info.filename, text))
    elif root.is_dir():
        for directory, _subdirs, files in root.walk(on_error=lambda err: (_ for _ in ()).throw(err)):
            if directory.name.casefold().endswith(".dist-info") and directory.parent.name.casefold() == "site-packages":
                for leaf in files:
                    if leaf.casefold() != "record":
                        continue
                    path = directory / leaf
                    if path.is_symlink() or not path.is_file():
                        continue
                    rel = path.relative_to(root).as_posix()
                    try:
                        text = path.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError):
                        continue
                    digests.update(_parse_wheel_record(rel, text))
    return digests


def _binary_needles(
    extra: Sequence[bytes], *, exclude_public_ci_homes: bool = False
) -> tuple[bytes, ...]:
    homes_and_toolchains = _home_paths(os.environ) | {
        os.environ[key] for key in ("CARGO_HOME", "RUSTUP_HOME") if os.environ.get(key)
    }
    if exclude_public_ci_homes:
        homes_and_toolchains = {
            value for value in homes_and_toolchains if not _is_public_ci_runner_path(value)
        }
    local = homes_and_toolchains | {str(Path(__file__).resolve().parents[3])}
    forbidden = [
        alias.encode()
        for value in local
        for alias in _path_aliases(value)
        if len(alias) > 3 and alias != "/home/builder"
    ]

    needles = set()
    for value in (*_STAGING_MARKERS, *forbidden, *extra):
        if not value:
            continue
        normalized = value.lower().replace(b"\\", b"/")
        needles.add(normalized)
        try:
            needles.add(
                normalized.decode().encode("utf-16le").lower().replace(b"\\", b"/")
            )
        except UnicodeDecodeError:
            pass  # A caller can supply an arbitrary byte marker.
    return tuple(needles)


def scan_release_binary_paths(
    name: str, content: bytes, *, extra_forbidden: Sequence[bytes] = ()
) -> None:
    """Inspect native/bytecode bytes without executing or unmarshalling them."""
    _check_binary(name, content, _binary_needles(extra_forbidden))


def _check_binary(
    name: str,
    content: bytes,
    project_needles: Sequence[bytes],
    dependency_needles: Sequence[bytes] | None = None,
    *,
    verified_wheel_digests: Mapping[str, bytes] | None = None,
) -> None:
    lower_name = name.replace("\\", "/").lstrip("/").casefold()
    outer_path = PurePosixPath(lower_name.split("!", 1)[0])
    leaf_name = PurePosixPath(lower_name.split("!")[-1]).name
    # Locked runtimes and wheels (including stdlib ensurepip bundled pip wheels)
    # can retain unrelated upstream builder names. Public CI runner home exemptions
    # additionally require GITHUB_ACTIONS=true, a non-nested site-packages path,
    # AND cryptographic SHA-256 provenance matching a sibling *.dist-info/RECORD.
    dependency = (
        (
            outer_path.parts[:1] == ("python",)
            or outer_path.parts[:3] == ("contents", "resources", "python")
            or "site-packages" in outer_path.parts[:-1]
        )
        and not leaf_name.startswith("invoicehub")
        and not leaf_name.endswith(_BYTECODE)
    )
    proven_locked_wheel = (
        "!" not in lower_name
        and dependency
        and dependency_needles is not None
        and verified_wheel_digests is not None
        and "site-packages" in outer_path.parts[:-1]
        and verified_wheel_digests.get(lower_name) == hashlib.sha256(content).digest()
    )
    active_needles = dependency_needles if proven_locked_wheel else project_needles
    data = content.lower().replace(b"\\", b"/")
    if any(needle in data for needle in active_needles):
        raise ReleaseContentError(f"build host or staging path found in {name}")
    if dependency:
        return
    if _USER_PATH.search(data) or _WIDE_USER_PATH.search(data):
        raise ReleaseContentError(f"local user path found in {name}")


def scan_release_binaries(root: Path, *, extra_forbidden: Sequence[bytes] = ()) -> int:
    """Gate a staged tree, executable or finished ZIP, including nested Python archives."""
    root = Path(root)
    project_needles = _binary_needles(extra_forbidden)
    in_ci = _is_confirmed_github_actions()
    dependency_needles = (
        _binary_needles(extra_forbidden, exclude_public_ci_homes=True) if in_ci else None
    )
    verified_wheel_digests = (
        _collect_verified_wheel_digests(root) if in_ci else {}
    )

    def check_name(name: str) -> None:
        for segment in name.split("!"):
            if "__pycache__" in PurePosixPath(segment.replace("\\", "/").casefold()).parts:
                raise ReleaseContentError(f"Python bytecode cache is forbidden in {name}")

    def inspect(name: str, stream: BinaryIO, *, depth: int = 0) -> int:
        lower = name.casefold().replace("\\", "/")
        if lower.endswith(_NESTED_ARCHIVES):
            if depth >= _MAX_NESTED_ARCHIVE_DEPTH:
                raise ReleaseContentError(
                    f"nested archive depth limit exceeded in {name}"
                )
            raw = stream.read()
            try:
                nested = zipfile.ZipFile(io.BytesIO(raw))
            except zipfile.BadZipFile:
                nested = None
            if nested is not None:
                nested_count = 0
                with nested:
                    for info in nested.infolist():
                        nested_name = f"{name}!{info.filename}"
                        check_name(nested_name)
                        if not info.is_dir():
                            with nested.open(info) as nested_member:
                                nested_count += inspect(
                                    nested_name, nested_member, depth=depth + 1
                                )
                return nested_count
            stream = io.BytesIO(raw)
        header = stream.read(4)
        if not (
            lower.endswith((*_NATIVE, *_BYTECODE, "invoicehub-desktop", "invoicehub"))
            or lower.startswith("contents/macos/")
            or header.startswith(_MAGIC)
        ):
            return 0
        _check_binary(
            name,
            header + stream.read(),
            project_needles,
            dependency_needles,
            verified_wheel_digests=verified_wheel_digests,
        )
        if lower.endswith(_BYTECODE):
            raise ReleaseContentError(f"Python bytecode is forbidden in {name}")
        return 1

    def fail_walk(error: OSError) -> None:
        raise error

    scanned = 0
    if root.is_symlink():
        raise ReleaseContentError("symlink as release scan root")
    if root.is_file() and root.suffix.casefold() == ".zip":
        with zipfile.ZipFile(root) as archive:
            for info in archive.infolist():
                check_name(info.filename)
                if not info.is_dir():
                    with archive.open(info) as member:
                        scanned += inspect(info.filename, member)
    elif root.is_file():
        check_name(root.name)
        with root.open("rb") as stream:
            scanned = inspect(root.name, stream)
    elif root.is_dir():
        # Unlike rglob, walk with on_error cannot silently skip an unreadable subtree.
        for directory, subdirs, files in root.walk(on_error=fail_walk):
            for leaf in subdirs + files:
                path = directory / leaf
                name = path.relative_to(root).as_posix()
                check_name(name)
                if path.is_symlink():
                    raise ReleaseContentError(f"symlink in release product: {name}")
                if not path.is_dir():
                    with path.open("rb") as stream:
                        scanned += inspect(name, stream)
    else:
        raise ReleaseContentError("missing release binary scan input")
    return scanned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan release content for credentials and local machine paths"
    )
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--dependency-prefix", action="append", default=[])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--binary", action="store_true")
    mode.add_argument("--cargo-staging", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.cargo_staging:
            env = release_build_env(args.root, args.cargo_staging)
            print(json.dumps(env["CARGO_ENCODED_RUSTFLAGS"]))
            return 0
        if args.binary:
            print(
                json.dumps(
                    {"ok": True, "scanned_binaries": scan_release_binaries(args.root)}
                )
            )
            return 0
        scanned = scan_release_tree(
            args.root, dependency_prefixes=args.dependency_prefix
        )
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        parser.exit(1, f"release content scan failed: {exc}\n")
    print(
        json.dumps(
            {
                "ok": True,
                "root": str(args.root.resolve()),
                "scanned_text_files": scanned,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
