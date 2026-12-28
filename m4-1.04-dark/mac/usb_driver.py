"""macOS replacement for ``app/workflow/win_usb_driver.py``.

No INF catalogs, no pnputil, no USBSTOR, no reboot, no Windows SetupAPI.
macOS claims the Sony M4 USB interface through libusb 1.0.30's Darwin capture
path (root authorization via AppleScript, see ``mac/admin.py``). All access is
strictly scoped to Sony VID 054C, PID 0DA5 (normal MSC) and 0336 (service).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
import time

from admin import is_root, run_privileged_helper
from platform_info import NORMAL_PID, SERVICE_PID, SONY_VID, iokit_sony_devices, usb_registry_probe
from local_json import atomic


ROOT = Path(__file__).resolve().parents[1]
HELPER = Path(__file__).resolve().parent / "helper.py"


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def body_tag_from_device(row: dict) -> str:
    """Per-body fingerprint; HASP-less, stable for the same camera + USB port."""
    source = "|".join(str(row.get(key) or "") for key in ("serial", "location_id", "product")).upper()
    return "body_" + hashlib.sha256(source.encode("utf-8")).hexdigest()[:8]


def _require_single_camera(probe: dict | None = None) -> dict:
    probe = probe or usb_registry_probe()
    total = probe["normal_count"] + probe["service_count"]
    if total == 0:
        raise RuntimeError("未检测到 Sony ILCE-7M4。请开机、将 USB 模式设为大容量存储并重新连接。")
    if total > 1:
        raise RuntimeError("检测到多台 Sony M4 或同时存在普通/服务身份，请一次只连接 1 台相机。")
    return probe


def inspect_camera_usb(devices=None) -> dict:
    """Match the shape consumed by ``service_session.ServiceManager.recover_usb``."""
    if devices is None:
        probe = usb_registry_probe()
        rows = probe["normal"] + probe["service"]
    elif isinstance(devices, dict) and "normal_count" in devices:
        probe = devices
        rows = probe.get("normal", []) + probe.get("service", [])
    else:
        # Upstream Windows code passes SetupAPI rows; allow a plain list for tests.
        rows = list(devices)

        def pid_of(row):
            raw = row.get("pid", row.get("idProduct", 0))
            return int(raw, 16) if isinstance(raw, str) and raw.lower().startswith("0x") else int(raw)

        normal = [r for r in rows if pid_of(r) == NORMAL_PID]
        service = [r for r in rows if pid_of(r) == SERVICE_PID]
        probe = dict(normal_count=len(normal), service_count=len(service), normal=normal, service=service)
    return dict(
        normal=probe["normal_count"] == 1,
        service=probe["service_count"] == 1,
        normal_count=probe["normal_count"],
        service_count=probe["service_count"],
        body_tag=body_tag_from_device(rows[0]) if rows else "default",
        rows=rows,
        platform="macOS",
    )


def ensure_winusb_for_service(evidence_dir: Path, *, on_line=None) -> dict:
    """Prepare the persistent Service Mode session on macOS.

    ``on_line`` is the ServiceManager logger. The name is kept for interface
    compatibility with the upstream 1.04 ServiceManager.
    """
    emit = on_line or (lambda msg: None)
    folder = Path(evidence_dir)
    folder.mkdir(parents=True, exist_ok=True)
    if not is_root():
        raise PermissionError(
            "macOS 捕获 Sony 相机 USB 接口需要管理员权限：请在桌面端点击「进入服务模式」"
            "以完成系统管理员授权。"
        )
    probe = _require_single_camera()
    snap = inspect_camera_usb(probe)
    mode = "service" if snap["service"] else "normal"
    emit("macOS USB 被动检测完成：VID 054C，模式 " + ("服务模式 0336" if mode == "service" else "普通模式 0DA5"))
    result = dict(
        phase="READY",
        mode=mode,
        body_tag=snap["body_tag"],
        platform="macOS",
        driver_policy="libusb_darwin_device_capture",
        inspected_at=_utc(),
    )
    atomic(folder / "mac_usb_prepare.json", result)
    return result


def _stop_lingering_service(folder: Path, emit) -> bool:
    try:
        from usb_session import service_device_count, stop_existing_service
        if service_device_count() != 1:
            return False
        emit("检测到相机仍在服务模式（PID 0336），正在发送退出指令…")
        return bool(stop_existing_service(folder / "stop_service"))
    except Exception as error:
        emit(f"退出残留服务模式提示：{error}")
        return False


def restore_normal_usb(evidence_dir: Path, *, on_line=None) -> dict:
    """Exit Service Mode if active and restore the macOS mass-storage mount."""
    emit = on_line or (lambda msg: None)
    folder = Path(evidence_dir)
    folder.mkdir(parents=True, exist_ok=True)
    exited = _stop_lingering_service(folder, emit)

    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        snap = inspect_camera_usb()
        if snap["normal"] and not snap["service"]:
            break
        time.sleep(0.4)

    snap = inspect_camera_usb()
    if snap["service"]:
        result = dict(
            phase="USB_RESTORE_WAITING",
            message="相机仍处于服务模式 0336，请重新插拔 USB 后再点击「恢复 USB」。",
            body_tag=snap["body_tag"],
        )
    else:
        message = "普通 USB 已恢复（PID 0DA5）；macOS 会自动重新挂载相机存储卷。"
        if is_root() and snap["normal"]:
            try:
                helper = run_privileged_helper(HELPER, "release", "0da5")
                if not helper.get("ok"):
                    message = "普通 USB 已恢复（PID 0DA5）；如未显示相机盘符，请重新插拔 USB。"
            except Exception as error:
                emit(f"macOS 存储卷重挂载提示：{error}")
        result = dict(
            phase="USB_RESTORE_COMPLETE",
            message=message,
            body_tag=snap["body_tag"],
            exited_service=exited,
            normal_pid=NORMAL_PID,
        )
    result.update(platform="macOS", inspected_at=_utc())
    atomic(folder / "mac_usb_restore.json", result)
    return result


def recover_usb() -> dict:
    """Entry used by ``simple_workflow._recover_usb`` (no Windows PS1)."""
    folder = ROOT / "state" / "mac_usb_recover" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    result = restore_normal_usb(folder)
    result["folder"] = str(folder)
    return result


def require_clear() -> None:
    """Compatibility shim for ``toolbox_engine.run_oneclick``.

    macOS has no Windows driver-restore pending state; camera session state is
    guarded by the shared operation lock instead.
    """
    return None
