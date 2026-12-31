"""Local OFDRW PNG adapter. This module never participates in invoice extraction."""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath

from invoice_hub.services.document_rendering import MuPDFPageImage

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_EXPANDED_BYTES = 128 * 1024 * 1024
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_PNG_BYTES = 32 * 1024 * 1024
MAX_FILES = 2048
MAX_PAGES = 200
MAX_PIXELS = 30_000_000
RENDER_TIMEOUT = 25
# Binds the Java adapter/build locks to the Python core build identity. Refresh
# only together with those inputs; the source contract checks the exact digest.
COMPONENT_SOURCE_FINGERPRINT = "43438691e41bdbf7d613de2d0248bdefb9ce5ddb99c55113a4cab03955fe9993"
DEV_OFD_COMPONENT_ENV = "INVOICE_HUB_DEV_OFD_COMPONENT"
_RENDER_SLOT = threading.BoundedSemaphore(1)
_DECLARATION = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)


class OFDPreviewError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _xml(content: bytes) -> ET.Element:
    if len(content) > MAX_XML_BYTES:
        raise OFDPreviewError("ofd_source_too_large")
    # Removing NUL also catches UTF-16/32 declarations before any XML parser runs.
    if _DECLARATION.search(content.replace(b"\x00", b"").decode("latin1")):
        raise OFDPreviewError("ofd_unsafe_document")
    try:
        return ET.fromstring(content)
    except (ET.ParseError, ValueError) as exc:
        raise OFDPreviewError("ofd_invalid_document") from exc


def _member_name(value: str) -> str:
    path = PurePosixPath(value)
    if (not value or "\\" in value or ":" in value or "\x00" in value
            or path.is_absolute() or any(p in {"", ".", ".."} for p in value.rstrip("/").split("/"))):
        raise OFDPreviewError("ofd_unsafe_document")
    return path.as_posix()


def _read_package(path: Path) -> tuple[dict[str, bytes], int]:
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_SOURCE_BYTES + 1)
        if len(raw) > MAX_SOURCE_BYTES:
            raise OFDPreviewError("ofd_source_too_large")
        members: dict[str, bytes] = {}
        names: set[str] = set()
        expanded = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist()) > MAX_FILES:
                raise OFDPreviewError("ofd_source_too_large")
            for info in archive.infolist():
                # ZipInfo normalizes Windows separators and truncates NULs in
                # filename. Validate the original ZIP name before that can hide
                # unsafe input from the extraction boundary.
                name = _member_name(info.orig_filename)
                mode = info.external_attr >> 16
                if name.casefold() in names or stat.S_ISLNK(mode) or info.flag_bits & 1:
                    raise OFDPreviewError("ofd_unsafe_document")
                names.add(name.casefold())
                if info.is_dir():
                    continue
                expanded += info.file_size
                if info.file_size > MAX_MEMBER_BYTES or expanded > MAX_EXPANDED_BYTES:
                    raise OFDPreviewError("ofd_source_too_large")
                content = archive.read(info)
                if name.lower().endswith((".xml", ".svg")):
                    _xml(content)
                members[name] = content
        root = _xml(members["OFD.xml"])
        ns = {"o": "http://www.ofdspec.org/2016"}
        bodies = root.findall("o:DocBody", ns)
        if root.tag != "{http://www.ofdspec.org/2016}OFD" or len(bodies) != 1:
            raise OFDPreviewError("ofd_unsupported_document")
        doc_ref = bodies[0].findtext("o:DocRoot", namespaces=ns)
        document = _xml(members[_member_name((doc_ref or "").strip().lstrip("/"))])
        pages = document.findall("o:Pages/o:Page", ns)
        if not pages or len(pages) > MAX_PAGES:
            raise OFDPreviewError("ofd_invalid_document")
        for name in members:
            if any(parent.as_posix() in members for parent in PurePosixPath(name).parents):
                raise OFDPreviewError("ofd_unsafe_document")
        return members, len(pages)
    except OFDPreviewError:
        raise
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile) as exc:
        raise OFDPreviewError("ofd_invalid_document") from exc


def ofd_text_layer(path: Path, page_number: int) -> dict:
    """Reuse the renderer's ZIP/XML checks and document order, never the ZIP listing order."""
    import math

    members, count = _read_package(path)
    if not 1 <= page_number <= count:
        raise OFDPreviewError("page_not_found")
    ns = {"o": "http://www.ofdspec.org/2016"}
    ref = _xml(members["OFD.xml"]).findtext("o:DocBody/o:DocRoot", namespaces=ns)
    doc_path = _member_name((ref or "").strip().lstrip("/"))
    doc = _xml(members[doc_path])
    loc = doc.findall("o:Pages/o:Page", ns)[page_number - 1].attrib["BaseLoc"]
    page_path = _member_name(loc.lstrip("/"))
    if not loc.startswith("/"):
        page_path = (PurePosixPath(doc_path).parent / page_path).as_posix()
    page = _xml(members[page_path])
    box = page.findtext("o:Area/o:PhysicalBox", namespaces=ns) or doc.findtext(
        "o:CommonData/o:PageArea/o:PhysicalBox", namespaces=ns)
    left, top, width, height = map(float, (box or "").split())
    if not (0 < width < 100000 and 0 < height < 100000):
        raise OFDPreviewError("ofd_invalid_document")
    words = []

    def iter_horizontal_text_objects(container):
        for child in list(container):
            tag = child.tag.rsplit("}", 1)[-1]
            if child.get("Visible") == "false" or child.get("CTM"):
                continue
            if tag == "TextObject":
                if child.get("ReadDirection", "0") == "0":
                    yield child
            elif tag == "PageBlock":
                yield from iter_horizontal_text_objects(child)

    # Only directly positioned horizontal objects (including non-transformed PageBlock
    # children common in Chinese e-invoice OFDs). Never guess CTM-transformed glyphs.
    for layer in page.findall("o:Content/o:Layer", ns):
        if layer.get("Visible") == "false" or layer.get("CTM"):
            continue
        for obj in iter_horizontal_text_objects(layer):
            x, y, w, h = map(float, obj.attrib["Boundary"].split())
            size = float(obj.attrib["Size"])
            for code in obj.findall("o:TextCode", ns):
                value = code.text or ""
                if not value.strip() or code.get("DeltaY"):
                    continue
                start = x - left + float(code.get("X", "0"))
                baseline = y - top + float(code.get("Y", str(size)))
                advance = sum(size if ord(c) > 127 else size * 0.55 for c in value)
                bounds = [start, baseline - size, min(x-left+w, start+advance), baseline+size*0.2]
                if all(math.isfinite(n) for n in bounds) and bounds[2] > start and size > 0 and h > 0:
                    words.append([*bounds, value])
    return {"width": width, "height": height, "rotation": 0, "words": words}


def _platform_id() -> str:
    machine = platform.machine().lower()
    if os.name == "nt" and machine in {"amd64", "x86_64"}:
        return "windows-x64"
    if platform.system() == "Darwin" and machine in {"arm64", "aarch64"}:
        return "macos-arm64"
    raise OFDPreviewError("ofd_renderer_unavailable")


def _policy_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace('"', '\\"')


def _font_loader_user_and_roots(
    home: Path,
    temp: Path,
    *,
    is_windows: bool | None = None,
) -> tuple[str, list[Path], list[Path]]:
    """Keep OFDRW FontLoader's user-font probe inside the active/isolated home boundary.

    OFDRW 2.4.0's ``FontLoader.init()`` builds the per-user font path from
    ``System.getProperty("user.name")`` (``/Users/%s/Library/Fonts/`` on macOS,
    ``C:\\Users\\%s\\AppData\\Local\\Microsoft\\Windows\\Fonts`` on Windows),
    ignoring ``user.home``. Passing a matched ``-Duser.name`` prevents Java's
    SecurityManager from failing when ``HOME`` / ``USERPROFILE`` is isolated
    without widening permissions to the real OS user's font directory.

    Returns ``(java_user_name, recursive_read_roots, exact_read_paths)``.
    """

    windows = (os.name == "nt") if is_windows is None else is_windows
    resolved_home = home.resolve()
    if windows:
        system_fonts = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts"
        user_fonts = resolved_home / "AppData/Local/Microsoft/Windows/Fonts"
        read_roots = [system_fonts, user_fonts]
        exact_paths: list[Path] = []
        if resolved_home.drive.casefold() == "c:":
            if resolved_home.parent.as_posix().casefold() == "c:/users" and resolved_home.name:
                java_user_name = resolved_home.name
            else:
                rel = "\\".join(resolved_home.parts[1:])
                java_user_name = f"..\\{rel}"
        else:
            # Windows cannot cross drives via relative ``..`` from C:\Users; point
            # FontLoader at a guaranteed-nonexistent leaf so it skips cleanly.
            sentinel = f"invoicehub-isolated-{temp.name}"
            if (Path("C:/Users") / sentinel).exists():
                sentinel = f"{sentinel}-{os.getpid()}"
            java_user_name = sentinel
            exact_paths.append(Path("C:/Users") / sentinel / "AppData/Local/Microsoft/Windows/Fonts")
        return java_user_name, read_roots, exact_paths

    user_fonts = resolved_home / "Library/Fonts"
    read_roots = [Path("/System/Library/Fonts"), Path("/Library/Fonts"), user_fonts]
    if resolved_home.parent == Path("/Users") and resolved_home.name:
        java_user_name = resolved_home.name
    else:
        rel = resolved_home.as_posix().lstrip("/")
        java_user_name = f"../{rel}"
    return java_user_name, read_roots, []


def _component_signature(root: Path, names: tuple[str, ...]) -> tuple[tuple, ...]:
    signatures = []
    for name in names:
        item = root / name
        resolved = item.resolve()
        info = item.stat()
        if item.is_symlink() or not resolved.is_relative_to(root) or not stat.S_ISREG(info.st_mode):
            raise ValueError("component path")
        signatures.append((name, str(resolved), info.st_ino, info.st_mode, info.st_size,
                           info.st_mtime_ns, info.st_ctime_ns))
    return tuple(signatures)


def verify_ofd_component(
    component_dir: Path,
    *,
    expected_platform: str | None = None,
    expected_fingerprint: str = COMPONENT_SOURCE_FINGERPRINT,
) -> dict:
    """Fail-closed integrity verification shared by runtime OFDRenderer and release verifiers."""
    raw_root = Path(component_dir)
    if raw_root.is_symlink() or not raw_root.is_dir():
        raise ValueError(f"OFD preview component directory is missing or symlinked: {raw_root}")
    root = raw_root.resolve()
    manifest_path = root / "component.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError(f"OFD preview component manifest is missing: {manifest_path}")
    manifest_signature = _component_signature(root, ("component.json",))
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"OFD preview component manifest is invalid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("OFD preview component manifest must be a JSON object")
    target_platform = expected_platform or _platform_id()
    if (
        manifest.get("schema_version") != 1
        or manifest.get("engine") != "ofdrw-2.4.0"
        or manifest.get("java_major") != 21
        or manifest.get("platform") != target_platform
        or manifest.get("source_fingerprint") != expected_fingerprint
    ):
        raise ValueError(
            "OFD preview component identity or source_fingerprint does not match this build"
        )
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("OFD preview component manifest has no files")
    validated_files: dict[str, str] = {}
    for raw_name, digest in files.items():
        if not isinstance(raw_name, str) or not isinstance(digest, str):
            raise ValueError("OFD preview component file entry is invalid")
        name = _member_name(raw_name)
        validated_files[name] = digest
    names = ("component.json", *sorted(validated_files))
    signature = _component_signature(root, names)
    if signature[0] != manifest_signature[0]:
        raise ValueError("OFD preview component changed during verification")
    for name, digest in validated_files.items():
        item = root / name
        if item.is_symlink() or not item.resolve().is_relative_to(root):
            raise ValueError(f"OFD preview component member path is unsafe: {name}")
        if hashlib.sha256(item.read_bytes()).hexdigest() != digest:
            raise ValueError(f"OFD preview component SHA-256 mismatch: {name}")
    java_name = "java/bin/java.exe" if target_platform == "windows-x64" else "java/bin/java"
    jars = [root / name for name in sorted(validated_files) if name.startswith("lib/") and name.endswith(".jar")]
    if java_name not in validated_files or "lib/ofd-preview.jar" not in validated_files or not jars:
        raise ValueError("OFD preview component is missing required Java runtime or JAR members")
    if _component_signature(root, names) != signature:
        raise ValueError("OFD preview component changed during verification")
    return {
        "root": root,
        "names": names,
        "signature": signature,
        "java": root / java_name,
        "jars": tuple(jars),
        "platform": target_platform,
        "engine": manifest["engine"],
        "source_fingerprint": manifest["source_fingerprint"],
    }


class OFDRenderer:
    def __init__(self, component_dir: Path | None = None):
        root = Path(__file__).resolve().parents[3]
        packaged = Path(sys.prefix) / "components" / "ofd-preview"
        is_release = (root / "invoice-hub-package.json").exists() or os.environ.get("INVOICE_HUB_RELEASE_MODE") == "1"
        is_built_core = (root / "invoice-hub-build.json").exists()
        # Packaged release builds only trust sys.prefix/components/ofd-preview and
        # ignore development environment overrides. Local Tauri development apps
        # carry invoice-hub-build.json without invoice-hub-package.json and run from
        # a checkout venv, so their launcher may point INVOICE_HUB_DEV_OFD_COMPONENT
        # at the repo's runtime/components/ofd-preview (still hash-verified below).
        dev_override = "" if is_release else os.environ.get(DEV_OFD_COMPONENT_ENV, "").strip()
        if component_dir is not None:
            self.component_dir = component_dir
        elif is_release or packaged.exists():
            self.component_dir = packaged
        elif dev_override and Path(dev_override).is_absolute():
            self.component_dir = Path(dev_override)
        elif is_built_core:
            self.component_dir = packaged
        else:
            self.component_dir = root / "runtime" / "components" / "ofd-preview"
        self._component_lock = threading.Lock()
        self._verified_component: tuple | None = None

    def _component(self) -> tuple[Path, list[Path]]:
        with self._component_lock:
            return self._checked_component()

    def _checked_component(self) -> tuple[Path, list[Path]]:
        root = self.component_dir.resolve()
        try:
            cached = self._verified_component
            # Page navigation must not reread the entire Java tree. Reuse hashes
            # only while root, manifest and every member's metadata are unchanged;
            # replacement, removal or permission changes invalidate the whole cache.
            if cached is not None:
                cached_root, names, signature, java, jars = cached
                if root == cached_root and _component_signature(root, names) == signature:
                    return java, list(jars)
            self._verified_component = None
            verified = verify_ofd_component(self.component_dir)
            self._verified_component = (
                verified["root"],
                verified["names"],
                verified["signature"],
                verified["java"],
                verified["jars"],
            )
            return verified["java"], list(verified["jars"])
        except (OSError, ValueError, KeyError, TypeError, OFDPreviewError) as exc:
            self._verified_component = None
            raise OFDPreviewError("ofd_renderer_unavailable") from exc

    def page_count(self, path: Path) -> int:
        if not _RENDER_SLOT.acquire(blocking=False):
            raise OFDPreviewError("ofd_renderer_busy")
        try:
            _, count = _read_package(path)
            self._component()
            return count
        finally:
            _RENDER_SLOT.release()

    def render(self, path: Path, page_number: int) -> MuPDFPageImage:
        if not _RENDER_SLOT.acquire(blocking=False):
            raise OFDPreviewError("ofd_renderer_busy")
        try:
            members, count = _read_package(path)
            if page_number < 1 or page_number > count:
                raise OFDPreviewError("page_not_found")
            java, jars = self._component()
            with tempfile.TemporaryDirectory(prefix="invoicehub-ofd-") as work:
                temp = Path(work).resolve()
                document = temp / "source"
                document.mkdir()
                try:
                    for name, content in members.items():
                        target = document / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(content)
                except OSError as exc:
                    raise OFDPreviewError("ofd_render_failed") from exc
                # OFDRW can follow resource references. Java 21's deny-by-default
                # policy confines reads to this copy/runtime/fonts, denies sockets
                # and process execution, and limits writes to this disposable dir.
                java_user_name, font_read_roots, font_exact_paths = _font_loader_user_and_roots(
                    Path.home(), temp
                )
                read_roots = [java.parent.parent, self.component_dir / "lib", *font_read_roots]
                policy = ['grant {', 'permission java.util.PropertyPermission "*", "read,write";',
                          'permission java.lang.RuntimePermission "accessDeclaredMembers";',
                          'permission java.lang.RuntimePermission "setIO";',
                          'permission java.lang.RuntimePermission "getClassLoader";',
                          'permission java.lang.RuntimePermission "loadLibrary.*";',
                          'permission java.lang.reflect.ReflectPermission "suppressAccessChecks";']
                for base in read_roots:
                    policy.append(f'permission java.io.FilePermission "{_policy_path(base)}/-", "read";')
                    policy.append(f'permission java.io.FilePermission "{_policy_path(base)}", "read";')
                for exact in font_exact_paths:
                    policy.append(f'permission java.io.FilePermission "{_policy_path(exact)}", "read";')
                policy.extend([f'permission java.io.FilePermission "{_policy_path(temp)}/-", "read,write,delete";',
                               f'permission java.io.FilePermission "{_policy_path(temp)}", "read";', '};'])
                policy_file = temp / "preview.policy"
                policy_file.write_text("\n".join(policy), encoding="utf-8")
                command = [str(java), "-Xms16m", "-Xmx384m", "-XX:ActiveProcessorCount=2",
                           "-Djava.awt.headless=true", "-Djava.security.manager=default",
                           f"-Djava.security.policy=={policy_file}", f"-Djava.io.tmpdir={temp}",
                           f"-Duser.home={temp}", f"-Duser.name={java_user_name}",
                           "-cp", os.pathsep.join(map(str, jars)),
                           "com.invoicehub.ofd.Preview", str(document), str(page_number)]
                # Never forward host RPC secrets, Java injection options or proxies.
                env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "LANG") if key in os.environ}
                env.update({"TMP": str(temp), "TEMP": str(temp), "TMPDIR": str(temp)})
                try:
                    result = subprocess.run(command, cwd=temp, env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                            timeout=RENDER_TIMEOUT, check=False,
                                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
                except subprocess.TimeoutExpired as exc:
                    raise OFDPreviewError("ofd_render_timeout") from exc
                except OSError as exc:
                    raise OFDPreviewError("ofd_renderer_unavailable") from exc
                if result.returncode == 3:
                    raise OFDPreviewError("ofd_font_unavailable")
                if result.returncode or len(result.stdout) < 16:
                    raise OFDPreviewError("ofd_render_failed")
                magic, width, height, length = struct.unpack(">4I", result.stdout[:16])
                png = result.stdout[16:]
                if (magic != 0x49484F31 or not 0 < width * height <= MAX_PIXELS
                        or not width or not height or length != len(png) or length > MAX_PNG_BYTES
                        or not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) < 24
                        or struct.unpack(">2I", png[16:24]) != (width, height)):
                    raise OFDPreviewError("ofd_render_failed")
                return MuPDFPageImage(png, width, height, "landscape" if width > height else "portrait")
        finally:
            _RENDER_SLOT.release()
