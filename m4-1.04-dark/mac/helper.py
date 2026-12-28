"""One-shot privileged macOS USB helper (VID 054C, PID 0DA5/0336 only).

Invoked by ``mac/admin.run_privileged_helper`` under AppleScript admin
authorization. Never sends camera authentication or payload commands; only
detaches / reattaches the kernel driver on interface 0 of a Sony M4 device.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for _relative in ("mac", "vendor/usb", "vendor/python"):
    _path = ROOT / _relative
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

ALLOWED = {0x0DA5, 0x0336}
VID = 0x054C


def _backend():
    import libusb_package
    import usb.core
    return usb.core, libusb_package.get_libusb1_backend()


def _unique_device(pid: int):
    usb_core, backend = _backend()
    devices = list(usb_core.find(find_all=True, idVendor=VID, idProduct=pid, backend=backend))
    if len(devices) != 1:
        raise RuntimeError(f"期望恰好 1 台 Sony 054C:{pid:04X}，实际枚举到 {len(devices)} 台")
    return devices[0], usb_core


def capture(pid: int) -> dict:
    from usb_capture import unmount_sony_disks
    unmounted = unmount_sony_disks(pid) if pid == 0x0DA5 else []
    dev, usb_util = _unique_device(pid)
    try:
        active = bool(dev.is_kernel_driver_active(0))
        detached = False
        if active:
            try:
                dev.detach_kernel_driver(0)
                detached = True
            except Exception as error:
                raise RuntimeError(
                    "macOS 内核驱动分离失败（需管理员授权、可移动卷权限，并确认没有其他程序占用相机 USB）："
                    + str(error)
                ) from error
        return dict(action="capture", vid=VID, pid=pid, kernel_driver_active_before=active,
                    detached=detached, unmounted=unmounted, captured=True, camera_commands=0)
    finally:
        try:
            usb_util.dispose_resources(dev)
        except Exception:
            pass


def release(pid: int) -> dict:
    dev, usb_util = _unique_device(pid)
    try:
        attached = False
        try:
            dev.attach_kernel_driver(0)
            attached = True
        except Exception:
            # macOS reattaches mass-storage drivers on re-enumeration; a
            # stalled attach here is not an error when returning to 0DA5.
            pass
        return dict(action="release", vid=VID, pid=pid, reattached=attached,
                    camera_commands=0)
    finally:
        try:
            usb_util.dispose_resources(dev)
        except Exception:
            pass


def probe(pid: int) -> dict:
    from usb_capture import claim_probe
    result = claim_probe(pid)
    result["action"] = "probe"
    return result


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ("capture", "release", "probe"):
        print(json.dumps(dict(ok=False, error="用法: helper.py capture|release|probe <0da5|0336>"), ensure_ascii=False))
        return 2
    try:
        pid = int(argv[1], 16)
        if pid not in ALLOWED:
            raise ValueError("PID 不在 Sony M4 白名单内")
        result = (capture(pid) if argv[0] == "capture"
                  else release(pid) if argv[0] == "release"
                  else probe(pid))
        payload = result if argv[0] == "probe" else dict(ok=True, **result)
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps(dict(ok=False, error=str(error)), ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
