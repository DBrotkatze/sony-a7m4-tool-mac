"""macOS host capability and passive camera enumeration.

This replaces the Windows-only ``app/agent_platform.py`` host boundary.
Passive probes never open a libusb handle, never claim a USB interface and
never mutate the camera. They are safe to call from an unprivileged GUI or
from ``--agent doctor``.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

SONY_VID = 0x054C
NORMAL_PID = 0x0DA5
SERVICE_PID = 0x0336
MAC_BUILD_ID = "1.04-mac-20261228-r1"

_ID_VALUE = r'(?:0x[0-9a-fA-F]+|\d+)'
_VENDOR_RE = re.compile(r'"?idVendor"?\s*=\s*(' + _ID_VALUE + r')')
_PRODUCT_RE = re.compile(r'"?idProduct"?\s*=\s*(' + _ID_VALUE + r')')
_LOCATION_RE = re.compile(r'"locationID"\s*=\s*(' + _ID_VALUE + r')')


def _parse_int(value: str) -> int:
    return int(value, 16) if value.lower().startswith("0x") else int(value, 10)


def capability(system=None, machine=None):
    """Return the same shape as the upstream Windows capability dict."""
    system = system or platform.system()
    machine = machine or platform.machine()
    supported = system == "Darwin" and machine.lower() in ("arm64", "x86_64")
    return dict(
        system=system,
        architecture=machine,
        supported=supported,
        code="SUPPORTED" if supported else "PLATFORM_NOT_VALIDATED",
        message="macOS arm64/x86_64" if supported else "此平台尚未完成实机适配，不能操作相机。",
        build_id=MAC_BUILD_ID,
    )


def _ioreg_snapshot(timeout=25):
    """Passive IOKit registry read; no IOKit service open, no libusb handle."""
    ioreg = shutil.which("ioreg")
    if not ioreg:
        raise RuntimeError("找不到 ioreg，无法执行 USB 被动枚举")
    result = subprocess.run(
        [ioreg, "-p", "IOUSB", "-l", "-w", "0"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("ioreg 被动枚举失败：" + (result.stderr.strip() or str(result.returncode)))
    return result.stdout


def iokit_sony_devices(text=None):
    """Parse Sony VID 054C devices from ioreg -p IOUSB output.

    Returns a list of dicts with vid/pid, product, serial and location_id.
    Devices are deduplicated by (location_id, vid, pid).
    """
    text = _ioreg_snapshot() if text is None else text
    entries = []
    # Each IOUSBHostDevice / IOUSBDevice block starts with "+-o ..." or "| +-o ..."
    blocks = re.split(r'(?m)^[ \t|`+\-]*o[ \t]+', text)
    for block in blocks[1:]:
        vmatch, pmatch = _VENDOR_RE.search(block), _PRODUCT_RE.search(block)
        if not vmatch or not pmatch:
            continue
        vid, pid = _parse_int(vmatch.group(1)), _parse_int(pmatch.group(1))
        if vid != SONY_VID or pid not in (NORMAL_PID, SERVICE_PID):
            continue
        product = re.search(r'"USB Product Name"\s*=\s*"([^"]*)"', block)
        serial = re.search(r'"USB Serial Number"\s*=\s*"([^"]*)"', block)
        location = _LOCATION_RE.search(block)
        entries.append(dict(
            vid=vid,
            pid=pid,
            product=product.group(1) if product else "",
            serial=serial.group(1) if serial else "",
            location_id=f"0x{_parse_int(location.group(1)):08X}" if location else "",
            registry_name=block.splitlines()[0].strip() if block.splitlines() else "",
        ))
    seen = set()
    unique = []
    for row in entries:
        key = (row["location_id"], row["vid"], row["pid"])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def usb_registry_probe():
    """Passive enumeration result matching agent_api.doctor expectations."""
    rows = iokit_sony_devices()
    normal = [r for r in rows if r["pid"] == NORMAL_PID]
    service = [r for r in rows if r["pid"] == SERVICE_PID]
    return dict(
        normal_count=len(normal),
        service_count=len(service),
        normal=normal,
        service=service,
        scope="passive_macos_iokit_only",
        device_operations=0,
    )


class MacHost:
    """Host boundary used by ``agent_api`` on macOS."""

    def probe(self):
        return usb_registry_probe()

    def launch(self, executable, job, dispatch):
        """Launch the local agent worker without an extra admin prompt.

        The elevated USB session is handled by the service host / CLI launcher;
        the agent worker only drives the documented JSON state machine.
        """
        import sys
        app = Path(executable)
        if app.is_dir():
            command = ["open", "-a", str(app), "--args", "--agent-worker", job, dispatch]
        else:
            command = [sys.executable, "-I", "-B", "-u", "-X", "utf8", str(app),
                       "agent-worker", job, dispatch]
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


@contextmanager
def file_lock(path):
    """Portable non-blocking bookkeeping lock; shared with agent_api."""
    import fcntl
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if handle.seek(0, 2) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def host():
    status = capability()
    if not status["supported"]:
        raise RuntimeError(status["message"])
    return MacHost()


def describe_environment():
    """Human-readable preflight summary for the GUI/CLI."""
    cap = capability()
    probe = usb_registry_probe()
    return dict(
        capability=cap,
        camera=probe,
        is_root=os.geteuid() == 0,
        osascript=bool(shutil.which("osascript")),
        ioreg=bool(shutil.which("ioreg")),
    )
