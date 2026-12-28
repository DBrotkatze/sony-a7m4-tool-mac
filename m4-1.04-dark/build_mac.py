#!/usr/bin/env python3
"""Build the macOS edition of M4 Camera Tool 1.04.

Inputs:
  * Upstream source checkout: ``no-fastboot-install/software``
  * Pinned public runtime ZIP (read by HTTP Range; only 2 small files needed)
  * macOS wheels from PyPI (pyusb, libusb-package, importlib_resources, ...)
  * A relocatable CPython 3.12+ runtime with tkinter (default: current Python)

Output:
  ``dist/M4相机工具.app`` (self-contained desktop app)
  ``dist/M4相机工具.command`` (double-clickable / CLI launcher with admin prompt)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zlib

HERE = Path(__file__).resolve().parent
DEFAULT_UPSTREAM = HERE.parent / "upstream/no-fastboot-install/software"
DEFAULT_CACHE = HERE.parent / "m4-cache"
DEFAULT_OUTPUT = HERE / "dist"
APP_NAME = "M4相机工具"
RELEASE_SCHEMA = "m4-clean-product-release/1"

# Pinned runtime files required by the shared authentication backend.
PINNED_REMOTE_FILES = (
    "vendor/sony_pmca/pmca/usb/constants.py",
    "vendor/sony_pmca/pmca/usb/crypto.py",
)
# Pure-Python / macOS wheels; versions follow upstream assets-sources.json.
MACOS_DEPS = (
    "pyusb==1.3.1",
    "libusb-package==1.0.30.0",
    "importlib_resources==7.1.0",
    "pyelftools==0.33",
)
OPTIONAL_DEPS = (
    "cryptography==50.0.2",
    "dissect.fat==3.13",
    "dissect.squashfs==1.12",
    "dissect.util==3.24",
    "dissect.cstruct==4.7",
    "dissect.extfs==3.15",
)
# Windows-only modules excluded from the macOS product.
WINDOWS_ONLY = (
    "app/driver",
    "app/driver_restore",
    "app/workflow/win_usb_driver.py",
    "app/workflow/driver_restart.py",
    "app/workflow/driver_restart.ps1",
    "app/workflow/driver_trust.ps1",
    "app/workflow/enroll.ps1",
    "app/workflow/standalone_usb_restore.ps1",
    "app/workflow/windows_snapshot.ps1",
)
PYTHON_STDLIB_SKIP = {"site-packages", "__pycache__", "test", "tests", "idlelib", "ensurepip", "turtledemo", "tkinter/demo"}


def sha256(path: Path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def http_range(urls, start: int, end: int, timeout: int = 45, attempts: int = 6) -> bytes:
    import time
    urls = [urls] if isinstance(urls, str) else list(urls)
    last_error = None
    for attempt in range(attempts):
        url = urls[attempt % len(urls)]
        request = urllib.request.Request(url, headers={
            "Range": f"bytes={start}-{end}",
            "User-Agent": "M4-Mac-Builder/1.0",
            "Accept": "application/octet-stream",
            "Connection": "close",
        })
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if response.status != 206:
                    raise RuntimeError(f"Range 请求失败：HTTP {response.status}")
                data = response.read()
                if len(data) != end - start + 1:
                    raise OSError(f"Range 长度不符：{len(data)} != {end - start + 1}")
                return data
        except (OSError, RuntimeError) as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(min(2 * (attempt + 1), 6))
    raise RuntimeError(f"GitHub 资产 Range 下载失败（{end - start + 1} B）：{last_error}")


def fetch_pinned_remote_files(upstream: Path, output: Path, cache: Path) -> dict:
    """Extract pinned vendor/sony_pmca files from the public ZIP via HTTP Range.

    Verified bytes are cached under ``cache/pinned-pmca`` so rebuilds work offline.
    """
    lock = json.loads((upstream / "assets-files.json").read_text(encoding="utf-8"))
    sources = json.loads((upstream / "assets-sources.json").read_text(encoding="utf-8"))
    urls = [url for url in (sources["input"].get("api_asset_url"), sources["input"]["archive_url"]) if url]
    size = sources["input"]["bytes"]
    expected_zip = sources["input"]["sha256"]
    if expected_zip != lock["source_package_sha256"]:
        raise ValueError("上游资产来源与锁定清单不一致")
    for url in urls:
        if urllib.parse.urlsplit(url).scheme != "https" or urllib.parse.urlsplit(url).hostname not in ("github.com", "api.github.com"):
            raise ValueError("资产 URL 必须为官方公开 GitHub HTTPS 地址")
    pinned_cache = cache / "pinned-pmca"
    pinned_cache.mkdir(parents=True, exist_ok=True)
    extracted = {}
    cached = all(
        (pinned_cache / relative).is_file()
        and sha256(pinned_cache / relative) == lock["files"][relative]["sha256"]
        for relative in PINNED_REMOTE_FILES
    )
    if not cached:
        tail = http_range(urls, size - 65536, size - 1)
        eocd = tail.rfind(b"PK\x05\x06")
        if eocd < 0:
            raise RuntimeError("无法定位 ZIP 中央目录")
        _, _, _, _, _, cd_size, cd_off, _ = struct.unpack_from("<IHHHHIIH", tail, eocd)
        chunks, remaining = [], cd_size
        offset = cd_off
        while remaining > 0:
            span = min(remaining, 65536)
            chunks.append(http_range(urls, offset, offset + span - 1))
            offset += span
            remaining -= span
        cd = b"".join(chunks)
        entries = {}
        pos = 0
        while pos < len(cd):
            if cd[pos:pos + 4] != b"PK\x01\x02":
                raise RuntimeError("ZIP 中央目录条目损坏")
            (_, _, _, method, _, _, crc, csize, usize, namelen, extralen, comlen,
             _, _, _, loff) = struct.unpack_from("<HHHHHHIIIHHHHHII", cd, pos + 4)
            name = cd[pos + 46:pos + 46 + namelen].decode("utf-8")
            entries[name] = (method, crc, csize, usize, loff)
            pos += 46 + namelen + extralen + comlen
        prefix = next(iter(entries)).split("/")[0] + "/"
        for relative in PINNED_REMOTE_FILES:
            member = prefix + relative
            if member not in entries:
                raise RuntimeError("资产 ZIP 中缺少：" + member)
            method, crc, csize, usize, loff = entries[member]
            local = http_range(urls, loff, loff + 30 + 1024)
            if local[:4] != b"PK\x03\x04":
                raise RuntimeError("ZIP 本地头损坏：" + member)
            _, _, _, lmethod, _, _, lcrc, lcsize, lusize, nl, el = struct.unpack_from("<IHHHHHIIIHH", local, 0)
            if (lmethod, lcrc, lcsize, lusize) != (method, crc, csize, usize):
                raise RuntimeError("ZIP 本地头与中央目录不一致：" + member)
            data = local[30 + nl + el:30 + nl + el + csize]
            if len(data) != csize:
                data = http_range(urls, loff + 30 + nl + el, loff + 30 + nl + el + csize - 1)
            raw = zlib.decompress(data, -15) if method == 8 else data
            if len(raw) != usize or zlib.crc32(raw) != crc:
                raise RuntimeError("ZIP 条目 CRC/长度校验失败：" + member)
            digest = sha256_bytes(raw)
            row = lock["files"].get(relative)
            if row is None or row["sha256"] != digest or row["bytes"] != len(raw):
                raise RuntimeError("锁定资产 SHA-256 不匹配：" + relative)
            (pinned_cache / relative).parent.mkdir(parents=True, exist_ok=True)
            (pinned_cache / relative).write_bytes(raw)
    for relative in PINNED_REMOTE_FILES:
        digest = sha256(pinned_cache / relative)
        row = lock["files"][relative]
        if row["sha256"] != digest or row["bytes"] != (pinned_cache / relative).stat().st_size:
            raise RuntimeError("缓存资产 SHA-256 不匹配：" + relative)
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pinned_cache / relative, target)
        extracted[relative] = digest
    return extracted


def install_macos_deps(cache: Path, vendor_dir: Path, python: Path):
    """Install platform-specific Python wheels into vendor/python + vendor/usb."""
    target = cache / "macos-vendor"
    target.mkdir(parents=True, exist_ok=True)
    marker = target / ".installed.json"
    required = MACOS_DEPS + OPTIONAL_DEPS
    installed = json.loads(marker.read_text()) if marker.exists() else {}
    if installed.get("deps") != list(required) or installed.get("python") != str(python):
        for path in target.iterdir():
            if path.name != ".installed.json":
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        cmd = [str(python), "-m", "pip", "install", "--target", str(target),
               "--only-binary=:all:", "--no-deps", *required]
        subprocess.run(cmd, check=True)
        marker.write_text(json.dumps({"deps": list(required), "python": str(python)}, indent=2) + "\n")
    # Split packages into the same layout used by upstream entry.py sys.path.
    usb_names = {"usb", "libusb_package", "importlib_resources"}
    squash_names = {"dissect", "dissect_squashfs", "dissect_fat"}
    for item in target.iterdir():
        if item.name.startswith(".installed"):
            continue
        if item.name in usb_names or item.name.startswith(("pyusb-", "libusb_package-", "importlib_resources-")):
            group = "vendor/usb"
        elif item.name in squash_names or item.name.startswith("dissect_"):
            group = "vendor/squashfs"
        else:
            group = "vendor/python"
        dest = vendor_dir / group / item.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_dir():
            shutil.rmtree(dest)
        elif dest.exists():
            dest.unlink()
        if item.is_dir():
            shutil.copytree(item, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy2(item, dest)
    dylib = vendor_dir / "vendor/usb/libusb_package/libusb-1.0.dylib"
    if not dylib.is_file():
        raise RuntimeError("macOS libusb-1.0.dylib 缺失")


def bundle_python(python: Path, resources: Path):
    """Copy a relocatable CPython runtime (stdlib + tkinter) into Resources/Python."""
    prefix = Path(sys.base_prefix)
    if sys.version_info < (3, 12):
        raise RuntimeError("需要 Python 3.12+，当前：" + sys.version)
    rt = resources / "Python"
    if rt.exists():
        shutil.rmtree(rt)
    (rt / "bin").mkdir(parents=True)
    (rt / "lib").mkdir(parents=True)
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    src_bin = prefix / "bin" / f"python{ver}"
    if not src_bin.exists():
        src_bin = Path(sys.executable)
    shutil.copy2(src_bin, rt / "bin/python3")
    (rt / "bin/python3").chmod(0o755)
    for name in (f"libpython{ver}.dylib", "libtcl9.0.dylib", "libtcl9tk9.0.dylib",
                 "tcl9.0", "tcl9", "tk9.0", "itcl4.3.5", "thread3.0.4"):
        src = prefix / "lib" / name
        if src.exists():
            if src.is_dir():
                shutil.copytree(src, rt / "lib" / name)
            else:
                shutil.copy2(src, rt / "lib" / name)
    stdlib = prefix / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    dest_stdlib = rt / "lib" / stdlib.name
    shutil.copytree(stdlib, dest_stdlib,
                    ignore=shutil.ignore_patterns(*PYTHON_STDLIB_SKIP),
                    symlinks=True)
    # Sanity check relocatability and tkinter.
    check = subprocess.run([str(rt / "bin/python3"), "-I", "-B", "-c",
                            "import sys, tkinter, hashlib; assert sys.version_info >= (3,12); "
                            "assert hasattr(hashlib, 'file_digest'); print(tkinter.TkVersion)"],
                           capture_output=True, text=True)
    if check.returncode != 0:
        raise RuntimeError("内嵌 Python 运行时自检失败：" + check.stderr.strip())
    target = rt / "bin/python3"
    sign_python_for_usb_access(target)
    return target


PYTHON_USB_ENTITLEMENTS = {
    # macOS 15.3+ gates ``iokit-open-service IOUSBHostInterface`` behind a TCC /
    # System Policy check. Without this, a root helper spawned by Authorization
    # Services is silently denied and libusb reports
    # ``IOCreatePlugInInterfaceForService: out of resources`` (-99).
    "com.apple.security.device.usb": True,
    # Hardened runtime needs these two to load the bundled libusb dylib and to
    # accept the env vars passed by the privileged FIFO service host.
    "com.apple.security.cs.disable-library-validation": True,
    "com.apple.security.cs.allow-dyld-environment-variables": True,
}


def sign_python_for_usb_access(python_path: Path):
    """Ad-hoc sign the bundled interpreter with USB device-access entitlements.

    Must run before ``write_manifest`` (signing changes the binary's SHA-256)
    and without ``codesign --deep`` on the outer .app, which would strip the
    nested entitlements again.
    """
    python_path = Path(python_path)
    if sys.platform != "darwin":
        return "skipped: not darwin"
    with tempfile.TemporaryDirectory(prefix="m4-entitlements-") as folder:
        plist = Path(folder) / "usb.entitlements"
        with plist.open("wb") as stream:
            plistlib.dump(PYTHON_USB_ENTITLEMENTS, stream)
        result = subprocess.run(
            ["codesign", "--force", "--sign", "-", "--entitlements", str(plist),
             "--options", "runtime", str(python_path)],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise RuntimeError("内嵌 Python USB 授权签名失败：" + result.stderr.strip())
    check = subprocess.run([str(python_path), "-I", "-B", "-c", "print('signed')"],
                           capture_output=True, text=True)
    if check.returncode != 0 or "signed" not in check.stdout:
        raise RuntimeError("USB 授权签名后 Python 不可运行：" + check.stderr.strip())
    return "ad-hoc + com.apple.security.device.usb"


def make_icon(resources: Path):
    """Create a simple native camera-shaped app icon (.icns) without external tools."""
    iconset = resources / "AppIcon.iconset"
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir()

    def png(size: int) -> bytes:
        w = h = size
        rows = []
        s = size / 512.0
        for y in range(h):
            row = bytearray([0])
            for x in range(w):
                nx, ny = x / s, y / s
                # Rounded square background
                cx = max(48 - nx, 0, nx - 464)
                cy = max(48 - ny, 0, ny - 464)
                inside = (nx > 48 and nx < 464 and ny > 48 and ny < 464) or (cx * cx + cy * cy <= 48 * 48)
                if not inside:
                    row += bytes((0, 0, 0, 0))
                    continue
                r, g, b = 32, 91, 67
                # Camera body
                if 118 <= nx <= 394 and 172 <= ny <= 352:
                    r, g, b = 240, 244, 238
                    # Viewfinder bump
                    if 164 <= nx <= 250 and 144 <= ny <= 172:
                        r, g, b = 240, 244, 238
                    # Lens
                    d = ((nx - 268) ** 2 + (ny - 262) ** 2) ** 0.5
                    if d <= 70:
                        r, g, b = 32, 59, 45
                    if d <= 46:
                        r, g, b = 82, 150, 114
                    if d <= 22:
                        r, g, b = 20, 42, 32
                    # Flash dot
                    if (nx - 150) ** 2 + (ny - 208) ** 2 <= 12 ** 2:
                        r, g, b = 211, 155, 66
                row += bytes((r, g, b, 255))
            rows.append(bytes(row))

        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        raw = b"".join(rows)
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9))
                + chunk(b"IEND", b""))

    for size in (16, 32, 128, 256, 512):
        (iconset / f"icon_{size}x{size}.png").write_bytes(png(size))
        (iconset / f"icon_{size}x{size}@2x.png").write_bytes(png(size * 2))
    result = subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(resources / "AppIcon.icns")],
                            capture_output=True, text=True)
    if result.returncode == 0:
        shutil.rmtree(iconset)
        return resources / "AppIcon.icns"
    shutil.rmtree(iconset)
    return None


def write_manifest(product: Path, version: str, agent_build_id: str):
    paths = [p for p in product.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
    files = {p.relative_to(product).as_posix(): sha256(p) for p in sorted(paths)}
    manifest = dict(
        schema=RELEASE_SCHEMA,
        version=version,
        platform="macOS",
        mac_build_id=agent_build_id,
        files=files,
        per_operation_validation="integrity_only",
        independent_full_readback=True,
        bundled_firmware=False,
        bundled_camera_libraries=False,
        automatic_camera_actions=False,
        runtime_compiler_bundled=False,
        startup_trust="macos_sha256_manifest_flock_read_lease",
        integrity_cache="macos_flock_no_write_or_delete",
        agent_interface="m4-agent/1",
        agent_build_id=agent_build_id,
    )
    (product / "app/release.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def build(upstream: Path, output: Path, cache: Path, python: Path, *, bundle_runtime: bool = True):
    upstream, output, cache, python = Path(upstream), Path(output), Path(cache), Path(python)
    sys.path.insert(0, str(HERE))
    from mac.patches import apply as apply_patches

    if not (upstream / "app/entry.py").is_file():
        raise FileNotFoundError("上游目录缺少 app/entry.py：" + str(upstream))
    version = re.search(r"VERSION\s*=\s*'([^']+)'", (upstream / "app/product_version.py").read_text()).group(1)
    agent_tree = (upstream / "app/agent_api.py").read_text(encoding="utf-8-sig")
    agent_build_id = re.search(r"BUILD_ID\s*=\s*'([^']+)'", agent_tree).group(1)

    if output.exists():
        # Non-destructive build: keep the previous release alongside the new one
        # instead of bulk-deleting a previously verified product directory.
        from datetime import datetime, timezone
        previous = output.parent / (output.name + ".previous-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S"))
        output.rename(previous)
        print(f"旧产物已保留至 {previous}", flush=True)
    output.mkdir(parents=True)
    app_contents = output / f"{APP_NAME}.app/Contents"
    resources = app_contents / "Resources"
    product = resources / "M4Tool"
    product.mkdir(parents=True)

    print("[1/7] 应用精确 macOS 源码补丁…", flush=True)
    patch_info = apply_patches(upstream, product)
    for relative in WINDOWS_ONLY:
        target = product / relative
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    # Replace entry.py with the macOS entrypoint and ship the mac/ package.
    shutil.copy2(HERE / "mac/entry.py", product / "app/entry.py")
    shutil.copytree(HERE / "mac", product / "mac",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # Remove patch templates that are build-time inputs only.
    for name in ("patch_recovery_registry.py", "patches.py"):
        (product / "mac" / name).unlink(missing_ok=True)

    print("[2/7] 远程按 Range 提取锁定 sony_pmca 资产…", flush=True)
    remote = fetch_pinned_remote_files(upstream, product, cache)
    for name in remote:
        (product / name).parent.mkdir(parents=True, exist_ok=True)

    print("[3/7] 安装 macOS 运行依赖…", flush=True)
    install_macos_deps(cache, product, python)

    print("[4/7] 复制许可证与文档…", flush=True)
    licenses = product / "licenses"
    licenses.mkdir(exist_ok=True)
    for name in ("THIRD_PARTY.md", "README.md", "CHANGELOG.md"):
        src = upstream / name
        if src.is_file():
            shutil.copy2(src, product / name)
    for name in ("LICENSE", "LICENSE-MIT-LEGACY"):
        src = upstream.parents[1] / name
        if src.is_file():
            shutil.copy2(src, licenses / name)
    hist = upstream / "HISTORICAL-LICENSE.md"
    if hist.is_file():
        shutil.copy2(hist, licenses / "HISTORICAL-LICENSE.md")
    shutil.copy2(HERE / "README.md", product / "README-macOS.md")
    shutil.copy2(HERE / "使用说明.md", product / "使用说明.md")

    print("[5/7] 打包可重定位 Python 运行时…", flush=True)
    runtime_python = bundle_python(python, resources) if bundle_runtime else Path(sys.executable)

    print("[6/7] 生成 .app 包与启动器…", flush=True)
    (app_contents / "MacOS").mkdir(parents=True, exist_ok=True)
    info = dict(
        CFBundleName=APP_NAME,
        CFBundleDisplayName=APP_NAME,
        CFBundleIdentifier="local.m4camera.tool",
        CFBundleVersion=version,
        CFBundleShortVersionString=version,
        CFBundleExecutable="launch",
        CFBundlePackageType="APPL",
        CFBundleSignature="????",
        LSMinimumSystemVersion="12.0",
        NSHighResolutionCapable=True,
        NSRemovableVolumesUsageDescription="需要访问相机 USB 存储卷以完成 Sony ILCE-7M4 服务模式准备。",
    )
    with (app_contents / "Info.plist").open("wb") as stream:
        plistlib.dump(info, stream)
    icon = make_icon(resources)
    if icon is not None:
        info["CFBundleIconFile"] = "AppIcon.icns"
        with (app_contents / "Info.plist").open("wb") as stream:
            plistlib.dump(info, stream)

    launch = f'''#!/bin/sh
# macOS launcher for {APP_NAME} {version}
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1
export M4_TOOL_SOURCE_ROOT="$RES/M4Tool"
if [ -x "$RES/Python/bin/python3" ]; then
    PY="$RES/Python/bin/python3"
else
    PY="$(command -v python3.13 || command -v python3.12 || command -v python3)"
fi
exec "$PY" -I -B -u -X utf8 "$RES/M4Tool/app/entry.py" "$@"
'''
    launch_path = app_contents / "MacOS/launch"
    launch_path.write_text(launch, encoding="utf-8")
    launch_path.chmod(0o755)

    # Command-line / double-click launcher.
    # Run the GUI unprivileged (Aqua requires the user's GUI session); admin
    # authorization is requested on demand by mac/admin.py when entering service
    # mode or performing USB capture, via a privileged FIFO service host.
    cmd = f'''#!/bin/sh
# {APP_NAME} macOS launcher (GUI runs as normal user; USB operations elevate on demand).
RES="$(cd "$(dirname "$0")/{APP_NAME}.app/Contents/Resources" && pwd)"
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1
export M4_TOOL_SOURCE_ROOT="$RES/M4Tool"
if [ -x "$RES/Python/bin/python3" ]; then
    PY="$RES/Python/bin/python3"
else
    PY="$(command -v python3.13 || command -v python3.12 || command -v python3)"
fi
exec "$PY" -I -B -u -X utf8 "$RES/M4Tool/app/entry.py" "$@"
'''
    cmd_path = output / f"{APP_NAME}.command"
    cmd_path.write_text(cmd, encoding="utf-8")
    cmd_path.chmod(0o755)

    print("[7/7] 生成完整性清单并自检…", flush=True)
    manifest = write_manifest(product, version, agent_build_id)
    check = subprocess.run([str(runtime_python), "-I", "-B", "-u", "-X", "utf8",
                            str(product / "app/entry.py"), "--check"],
                           capture_output=True, text=True)
    if check.returncode != 0:
        raise RuntimeError("构建自检失败：" + check.stderr.strip())
    check_data = json.loads(check.stdout)
    if check_data.get("version") != version or check_data.get("integrity") is not True:
        raise RuntimeError("自检结果异常：" + check.stdout)
    # No --deep: re-signing nested code would strip the entitlements we just
    # applied to Resources/Python/bin/python3.
    sign = subprocess.run(["codesign", "--force", "--sign", "-", str(output / f"{APP_NAME}.app")],
                          capture_output=True, text=True)
    codesign = "ad-hoc" if sign.returncode == 0 else "skipped: " + sign.stderr.strip()
    entitlements = subprocess.run(["codesign", "-d", "--entitlements", "-", str(runtime_python)],
                                  capture_output=True, text=True)
    if entitlements.returncode != 0 or "com.apple.security.device.usb" not in entitlements.stdout + entitlements.stderr:
        raise RuntimeError("内嵌 Python 的 USB 授权 entitlements 在最终签名后丢失")
    report = dict(
        codesign=codesign,
        python_usb_entitlements="com.apple.security.device.usb",
        version=version,
        platform="macOS",
        mac_build_id="1.04-mac-20261228-r1",
        agent_build_id=agent_build_id,
        product=str(product),
        app_bundle=str(output / f"{APP_NAME}.app"),
        command_launcher=str(cmd_path),
        python_runtime=str(runtime_python),
        manifest_files=len(manifest["files"]),
        pinned_remote_files=remote,
        patches=patch_info,
        check=check_data,
    )
    (HERE / "build-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, default=DEFAULT_UPSTREAM)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--use-host-python", action="store_true", help="不内嵌 Python 运行时")
    args = parser.parse_args()
    build(args.upstream, args.output, args.cache, args.python, bundle_runtime=not args.use_host_python)


if __name__ == "__main__":
    main()
