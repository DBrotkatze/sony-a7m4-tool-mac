"""macOS Provider implementing the interface expected by ``toolbox_engine``.

Replaces ``app/workflow/user_provider.Provider`` (Windows PowerShell broker,
driver enrollment, USBSTOR verification) with a macOS libusb + IOKit provider.
The cryptographic camera session itself is shared verbatim with the Windows
build via ``app/protocol/identity.py`` and ``app/usb/usb_session.py``.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
from pathlib import Path
import time

from admin import is_root
from platform_info import capability, usb_registry_probe
from usb_driver import _require_single_camera, body_tag_from_device
from local_json import atomic
from state_io import atomic_json, read_json

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "app"


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest_of(row: dict) -> str:
    source = "|".join(str(row.get(key) or "") for key in ("serial", "location_id", "product")).upper()
    return hashlib.sha256(source.encode("utf-8")).hexdigest().lower()


class MacProvider:
    """Single-session provider for 1.04 toolbox flows on macOS."""

    def __init__(self):
        self.session_identity = None
        self.session_instance_sha256 = None
        self.row = None

    def check(self):
        status = capability()
        if not status["supported"]:
            raise RuntimeError(status["message"])
        return status

    def current_body_sha256(self) -> str:
        return self.session_instance_sha256 or ""

    def current_body_tag(self) -> str:
        digest = self.current_body_sha256()
        return digest[:8] if len(digest) >= 8 else "default"

    def _refresh(self):
        probe = _require_single_camera()
        rows = probe["normal"] or probe["service"]
        self.row = rows[0]
        digest = _digest_of(self.row)
        if self.session_instance_sha256 is None:
            self.session_instance_sha256 = digest
        elif self.session_instance_sha256 != digest:
            raise RuntimeError("本次操作中途检测到机身变化，请保持同一台 M4 连接。")
        return probe

    def preflight(self, folder: Path):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.check()
        if not is_root():
            raise PermissionError(
                "需要管理员权限才能捕获相机 USB 接口：请通过「M4相机工具.command」启动，"
                "或先在桌面端点击「进入服务模式」完成系统授权。"
            )
        probe = self._refresh()
        atomic(folder / "mac_preflight.json", dict(
            schema="m4-mac-preflight/1", at=_utc(), body_tag=body_tag_from_device(self.row),
            normal_count=probe["normal_count"], service_count=probe["service_count"],
            platform="macOS", driver_policy="libusb_darwin_device_capture",
        ))

    def bind(self, folder: Path):
        """No INF/driver installation on macOS; re-check the single camera."""
        self._refresh()
        atomic(Path(folder) / "mac_bind.json", dict(
            schema="m4-mac-bind/1", at=_utc(), mode="libusb_darwin",
            body_tag=body_tag_from_device(self.row),
        ))

    @contextmanager
    def session(self, folder: Path):
        out = Path(folder) / "execution"
        out.mkdir(exist_ok=False)
        path = BASE / "protocol/identity.py"
        spec = importlib.util.spec_from_file_location("bound_m4_usb_session", path)
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        backend = helper.backend(out)
        with backend.ResearchSession(out / "session", expected=self.session_identity) as session:
            atomic(out / "identity.private.json", session.identity)
            atomic(out / "libraries.json", helper.libraries(session, out))
            yield session

    def hold_session(self, session):
        session.wire.healthy = False

    def normal_ready(self, folder: Path) -> bool:
        probe = usb_registry_probe()
        return probe["normal_count"] == 1 and probe["service_count"] == 0

    def wait_for_normal(self, folder: Path, *, timeout=45, clock=time.monotonic, sleep=time.sleep):
        deadline = clock() + timeout
        while True:
            probe = usb_registry_probe()
            if probe["normal_count"] == 1 and probe["service_count"] == 0:
                self._refresh()
                return True
            if probe["normal_count"] + probe["service_count"] > 1:
                raise RuntimeError("检测到多台相机或身份冲突，未自动恢复 USB。")
            if clock() >= deadline:
                return False
            sleep(min(2, max(0, deadline - clock())))

    def restore(self, folder: Path, confirmation=False) -> str:
        """macOS does not swap system drivers; re-enumeration restores the mount."""
        from usb_driver import restore_normal_usb
        result = restore_normal_usb(folder)
        atomic(Path(folder) / "mac_restore.json", result)
        return "VERIFIED" if result["phase"] == "USB_RESTORE_COMPLETE" else result["phase"]
