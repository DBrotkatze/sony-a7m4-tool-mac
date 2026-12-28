"""macOS USB interface capture for Sony ILCE-7M4 (VID 054C, PID 0DA5/0336).

On Windows the WinUSB INF replaces USBSTOR, so bulk transfers never collide with
a mass-storage driver. macOS keeps ``AppleUSBMassStorage`` attached to interface
0 until libusb performs Darwin device capture (``IOServiceAuthorize`` +
``USBDeviceReEnumerate(kUSBReEnumerateCaptureDeviceBit)``), which requires root.

Before detaching, unmount (never eject) the camera's card so the kernel driver
is not cut off mid-I/O; otherwise IOKit retains a stale exclusive-open and
``libusb_claim_interface`` fails with ``LIBUSB_ERROR_OTHER (-99)``.
"""
from __future__ import annotations

import plistlib
import subprocess
import sys

SONY_VID = 0x054C
NORMAL_PID = 0x0DA5
SERVICE_PID = 0x0336
_DETACHED = set()


def _iterate_ioreg(node):
    yield node
    for child in node.get("IORegistryEntryChildren") or []:
        yield from _iterate_ioreg(child)


def sony_whole_disks(pid: int | None = None) -> list[str]:
    """BSD whole-disk names (e.g. ``disk5``) mounted from a Sony camera."""
    if sys.platform != "darwin":
        return []
    try:
        out = subprocess.run(
            ["/usr/sbin/ioreg", "-a", "-r", "-c", "IOUSBHostDevice", "-l"],
            capture_output=True, timeout=20, check=False,
        ).stdout
        if not out or not out.strip():
            return []
        tops = plistlib.loads(out)
    except Exception:
        return []
    if isinstance(tops, dict):
        tops = [tops]
    disks = []
    for top in tops:
        for dev in _iterate_ioreg(top):
            if not isinstance(dev, dict):
                continue
            if dev.get("IOObjectClass") != "IOUSBHostDevice":
                continue
            if dev.get("idVendor") != SONY_VID:
                continue
            if pid is not None and dev.get("idProduct") != pid:
                continue
            for node in _iterate_ioreg(dev):
                if not isinstance(node, dict):
                    continue
                name = node.get("BSD Name")
                if node.get("IOObjectClass") == "IOMedia" and node.get("Whole") and name:
                    if name not in disks:
                        disks.append(str(name))
    return disks


def unmount_sony_disks(pid: int | None = None, recorder=None) -> list[str]:
    """Unmount (not eject) Sony camera volumes; never writes to the card."""
    note = getattr(recorder, "note", None) if recorder is not None else None
    unmounted = []
    for disk in sony_whole_disks(pid):
        try:
            result = subprocess.run(
                ["/usr/sbin/diskutil", "unmountDisk", "/dev/" + disk],
                capture_output=True, text=True, timeout=30, check=False,
            )
        except Exception as error:
            if note:
                note("mac_unmount_disk", {"disk": disk, "error": str(error)})
            continue
        if result.returncode == 0:
            unmounted.append(disk)
            if note:
                note("mac_unmount_disk", {"disk": disk, "ok": True})
        elif note:
            note("mac_unmount_disk", {"disk": disk, "rc": result.returncode,
                                      "detail": (result.stdout + result.stderr).strip()[-300:]})
    return unmounted


def prepare_interface(dev, recorder=None) -> bool:
    """Detach the kernel driver on interface 0 before the first bulk transfer."""
    if sys.platform != "darwin":
        return False
    pid = int(getattr(dev, "idProduct", 0))
    if int(getattr(dev, "idVendor", 0)) != SONY_VID or pid not in (NORMAL_PID, SERVICE_PID):
        return False
    key = (getattr(dev, "bus", None), getattr(dev, "address", None), pid)
    if key in _DETACHED:
        return False
    import usb.core

    unmounted = unmount_sony_disks(pid, recorder) if pid == NORMAL_PID else []
    note = getattr(recorder, "note", None) if recorder is not None else None
    try:
        active = bool(dev.is_kernel_driver_active(0))
    except NotImplementedError:
        active = False
    detached = False
    if active:
        try:
            dev.detach_kernel_driver(0)
            detached = True
        except usb.core.USBError as error:
            raise RuntimeError(
                "macOS 无法从系统磁盘驱动接管相机 USB 接口 (rc=%s: %s)："
                "请确认已通过「进入服务模式」完成管理员授权，关闭访达/照片等占用相机的程序，"
                "并重新插拔 USB 后重试。" % (error.errno, error)
            ) from error
    _DETACHED.add(key)
    if note:
        note("mac_usb_capture", {"pid": hex(pid), "kernel_driver_active": active,
                                 "detached": detached, "unmounted": unmounted})
    return detached


LIBUSB_ERROR_OTHER = -99


def friendly_usb_error(exc):
    """Turn libusb's opaque ``Other error`` into an actionable macOS hint.

    On macOS 15.3+, ``LIBUSB_ERROR_OTHER`` from ``libusb_claim_interface`` is
    ``IOCreatePlugInInterfaceForService: out of resources (0xe00002be)``: the
    USB device-access TCC/System Policy check rejected the ``IOUSBHostInterface``
    user client. It is not a kernel-state or camera-authentication failure. The
    fix is ``com.apple.security.device.usb`` on the bundled interpreter plus
    ``launchctl asuser <uid>`` so the root helper runs in the GUI session.
    Running ``usb-probe`` confirms it without sending any camera command.
    """
    if getattr(exc, "backend_error_code", None) == LIBUSB_ERROR_OTHER:
        return RuntimeError(
            "macOS 拒绝了对相机 USB 接口的访问（IOUSBLib: out of resources / "
            "LIBUSB_ERROR_OTHER，错误码 0xe00002be）。这是 macOS 15.3+ 的 USB 设备访问"
            "授权拦截，不是相机认证或线材故障。请确认使用的是本版本构建的 "
            "M4相机工具.command（内嵌 Python 已附加 com.apple.security.device.usb 授权，"
            "特权进程通过 launchctl asuser 运行在你的登录会话中）；"
            "若仍出现，运行 ./M4相机工具.command usb-probe 查看诊断，"
            "并在「系统设置 > 隐私与安全性」中允许本工具的 USB 设备访问。"
        )
    return exc


def claim_probe(pid: int | None = None) -> dict:
    """Exercise the real capture sequence once as root, sending no camera commands.

    Claiming interface 0 without first detaching ``IOUSBMassStorageInterfaceNub``
    always fails on a freshly enumerated camera, so a plain claim is not a valid
    health check. This mirrors what ``prepare_interface`` does and restores the
    kernel driver afterwards.
    """
    import usb.core
    import usb.util

    backend = _backend()[1]
    rows = list(usb.core.find(find_all=True, idVendor=SONY_VID, backend=backend))
    if pid is not None:
        rows = [r for r in rows if r.idProduct == pid]
    if len(rows) != 1:
        return dict(ok=False, error=f"期望恰好 1 台 Sony 054C:{pid or '*'}，实际 {len(rows)} 台")
    dev = rows[0]
    detached = False
    try:
        unmounted = unmount_sony_disks(pid) if pid == NORMAL_PID else []
        active = bool(dev.is_kernel_driver_active(0))
        if active:
            dev.detach_kernel_driver(0)
            detached = True
        usb.util.claim_interface(dev, 0)
        usb.util.release_interface(dev, 0)
        return dict(ok=True, pid=hex(dev.idProduct), kernel_driver_active=active,
                    captured=detached, unmounted=unmounted,
                    interface_claim="OK", camera_commands=0)
    except usb.core.USBError as error:
        friendly = friendly_usb_error(error)
        return dict(ok=False, pid=hex(dev.idProduct),
                    error=str(friendly) if isinstance(friendly, RuntimeError) else str(error),
                    backend_error_code=getattr(error, "backend_error_code", None),
                    camera_commands=0)
    finally:
        if detached:
            try:
                dev.attach_kernel_driver(0)
            except Exception:
                pass
        usb.util.dispose_resources(dev)


def _backend():
    import libusb_package
    import usb.core
    return usb.core, libusb_package.get_libusb1_backend()
