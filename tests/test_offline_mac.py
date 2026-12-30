#!/usr/bin/env python3
"""Offline validation for the macOS edition (no camera required)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
PRODUCT = PROJECT / "dist/M4相机工具.app/Contents/Resources/M4Tool"
UPSTREAM = PROJECT.parent / "upstream/no-fastboot-install/software"
PYTHON = PRODUCT.parent / "Python/bin/python3"
if not PYTHON.is_file():
    PYTHON = Path(sys.executable)

RELEASE = PRODUCT / "app/release.json"
ENTRY = PRODUCT / "app/entry.py"

SAMPLE_IOREG = """
+-o AppleUSBHostDevice  <class AppleUSBHostDevice, id 0x100000123>
    {
      "idVendor" = 0x054c
      "idProduct" = 0x0da5
      "USB Product Name" = "ILCE-7M4"
      "USB Serial Number" = "00012345"
      "locationID" = 0x02100000
    }
+-o AppleUSBHostDevice  <class AppleUSBHostDevice, id 0x100000124>
    {
      "idVendor" = 0x054c
      "idProduct" = 0x0da5
      "USB Product Name" = "ILCE-7M4"
      "USB Serial Number" = "00012345"
      "locationID" = 0x02100000
    }
+-o AppleUSBHostDevice  <class AppleUSBHostDevice, id 0x100000125>
    {
      "idVendor" = 0x054c
      "idProduct" = 0x0336
      "USB Product Name" = "ILCE-7M4 Service"
      "USB Serial Number" = "00099999"
      "locationID" = 0x02200000
    }
+-o Unrelated  <class AppleUSBHostDevice, id 0x100000126>
    {
      "idVendor" = 0x046d
      "idProduct" = 0xc52b
    }
"""


def run_entry(*args, env=None):
    e = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1", M4_TOOL_SOURCE_ROOT=str(PRODUCT))
    if env:
        e.update(env)
    return subprocess.run([str(PYTHON), "-I", "-B", "-u", "-X", "utf8", str(ENTRY), *args],
                          capture_output=True, text=True, timeout=60, env=e)


class MacEditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not PRODUCT.is_dir():
            raise unittest.SkipTest("尚未构建 dist/M4相机工具.app；请先运行 build_mac.py")

    def _load(self, name):
        path = PRODUCT / "mac" / (name + ".py")
        import importlib.util
        spec = importlib.util.spec_from_file_location("m4mac_test_" + name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod

    def test_01_release_manifest_integrity(self):
        manifest = json.loads(RELEASE.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "m4-clean-product-release/1")
        self.assertEqual(manifest["platform"], "macOS")
        self.assertEqual(manifest["version"], "1.04")
        files = manifest["files"]
        self.assertIn("app/entry.py", files)
        self.assertIn("app/rpc_worker/libJit_template.so", files)
        self.assertIn("vendor/usb/libusb_package/libusb-1.0.dylib", files)
        for relative, expected in files.items():
            path = PRODUCT / relative
            self.assertTrue(path.is_file(), "清单文件缺失：" + relative)
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(actual, expected, "完整性校验失败：" + relative)
        check = run_entry("--check")
        self.assertEqual(check.returncode, 0, check.stderr)
        data = json.loads(check.stdout)
        self.assertEqual(data["version"], "1.04")
        self.assertTrue(data["integrity"])
        self.assertEqual(data["platform"], "macOS")
        self.assertEqual(data["device_operations"], 0)

    def test_02_capability_and_iokit_parser(self):
        platform_info = self._load("platform_info")
        self.assertTrue(platform_info.capability("Darwin", "arm64")["supported"])
        self.assertTrue(platform_info.capability("Darwin", "x86_64")["supported"])
        self.assertFalse(platform_info.capability("Windows", "AMD64")["supported"])
        rows = platform_info.iokit_sony_devices(SAMPLE_IOREG)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["pid"] for r in rows}, {0x0DA5, 0x0336})
        # Real macOS ioreg prints decimal IDs and locationID, not hex.
        decimal_ioreg = """
  | +-o ILCE-7M4@01200000  <class IOUSBHostDevice, id 0x100001605>
  |     {
  |       "USB Product Name" = "ILCE-7M4"
  |       "locationID" = 18874368
  |       "USB Serial Number" = "D07A5034309D"
  |       "idProduct" = 3493
  |       "idVendor" = 1356
  |     }
"""
        real_rows = platform_info.iokit_sony_devices(decimal_ioreg)
        self.assertEqual(len(real_rows), 1)
        self.assertEqual(real_rows[0]["vid"], 0x054C)
        self.assertEqual(real_rows[0]["pid"], 0x0DA5)
        self.assertEqual(real_rows[0]["serial"], "D07A5034309D")
        self.assertEqual(real_rows[0]["location_id"], "0x01200000")
        import inspect
        self.assertNotIn('"-a"', inspect.getsource(platform_info._ioreg_snapshot))
        original = platform_info._ioreg_snapshot
        platform_info._ioreg_snapshot = lambda timeout=25: SAMPLE_IOREG
        try:
            probe = platform_info.usb_registry_probe()
            self.assertEqual(probe["normal_count"], 1)
            self.assertEqual(probe["service_count"], 1)
            self.assertEqual(probe["device_operations"], 0)
        finally:
            platform_info._ioreg_snapshot = original

    @classmethod
    def setup_paths(cls):
        root = PRODUCT
        for relative in ("app", "mac", "vendor/python", "vendor/usb", "vendor/squashfs",
                         "app/container", "app/provider", "app/reader", "app/workflow", "app/ui",
                         "app/usb", "app/receiver_custom", "app/receiver_stock"):
            path = root / relative
            if path.is_dir() and str(path) not in sys.path:
                sys.path.insert(0, str(path))

    def test_03_macos_usb_driver_state(self):
        self.setup_paths()
        import usb_driver
        snap = usb_driver.inspect_camera_usb([
            {"pid": 0x0DA5, "serial": "00012345", "location_id": "0x02100000"},
        ])
        self.assertTrue(snap["normal"])
        self.assertFalse(snap["service"])
        self.assertTrue(re.fullmatch(r"body_[0-9a-f]{8}", snap["body_tag"]))
        with tempfile.TemporaryDirectory() as tmp:
            probe = dict(normal_count=1, service_count=0,
                         normal=[{"pid": 0x0DA5, "serial": "00012345", "location_id": "0x02100000"}],
                         service=[])
            old_probe, old_root = usb_driver.usb_registry_probe, usb_driver.is_root
            usb_driver.usb_registry_probe = lambda: probe
            usb_driver.is_root = lambda: True
            try:
                res = usb_driver.ensure_winusb_for_service(Path(tmp), on_line=lambda m: None)
                self.assertEqual(res["mode"], "normal")
                self.assertEqual(res["phase"], "READY")
                self.assertTrue((Path(tmp) / "mac_usb_prepare.json").is_file())
            finally:
                usb_driver.usb_registry_probe, usb_driver.is_root = old_probe, old_root
        usb_driver.require_clear()

    def test_04_no_windows_runtime_dependencies(self):
        # mac/ adaptation layer and rewritten entrypoints must be 100% Windows-free.
        forbidden = ("ctypes.WinDLL", "ctypes.windll", "msvcrt", "os.startfile",
                     "python.exe", "CREATE_NO_WINDOW", "SystemRoot", "ProgramData")
        critical = list((PRODUCT / "mac").glob("*.py")) + [PRODUCT / "app/entry.py"]
        bad = []
        for path in critical:
            text = path.read_text(encoding="utf-8", errors="replace")
            for token in forbidden:
                if token in text:
                    bad.append((path.relative_to(PRODUCT).as_posix(), token))
        self.assertEqual(bad, [], "适配层仍存在 Windows 运行时依赖：" + repr(bad))
        # Every Python module in the product must import cleanly on macOS.
        self.setup_paths()
        failures = []
        for path in sorted((PRODUCT / "app").rglob("*.py")):
            if path.name == "entry.py" or "__pycache__" in path.parts:
                continue
            name = "m4mac_sweep_" + path.stem
            import importlib.util
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(module)
            except Exception as error:
                failures.append((path.relative_to(PRODUCT).as_posix(), type(error).__name__, str(error)))
        self.assertEqual(failures, [], "存在无法在 macOS 导入的模块：" + repr(failures))

    def test_05_gui_imports_and_headless(self):
        self.setup_paths()
        import simple_app  # noqa: F401
        import backend_bridge  # noqa: F401
        import service_session  # noqa: F401
        import toolbox_engine  # noqa: F401
        import simple_workflow  # noqa: F401
        self.assertTrue(backend_bridge.PYTHON.is_file() or backend_bridge.PYTHON.name.startswith("python"))

    def test_06_macos_file_locks(self):
        self.setup_paths()
        import importlib.util
        spec = importlib.util.spec_from_file_location("m4mac_provider_engine", PRODUCT / "app/provider/engine.py")
        engine_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(engine_mod)
        single_instance = engine_mod.single_instance
        from recovery_registry import request_guard, recovery_root
        from integrity_lease import acquire
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with single_instance(folder):
                with self.assertRaises(RuntimeError):
                    with single_instance(folder):
                        pass
            import threading
            with request_guard(folder):
                # Same thread is intentionally reentrant; another thread must conflict.
                with request_guard(folder):
                    pass
                outcome = []

                def other_thread():
                    try:
                        with request_guard(folder):
                            outcome.append("acquired")
                    except RuntimeError as error:
                        outcome.append("blocked:" + str(error))

                worker = threading.Thread(target=other_thread)
                worker.start()
                worker.join(timeout=5)
                self.assertTrue(outcome and outcome[0].startswith("blocked:"))
            target = folder / "pinned.txt"
            target.write_text("hello", encoding="utf-8")
            lease = acquire(target)
            try:
                self.assertEqual(lease.sha256, hashlib.sha256(b"hello").hexdigest())
                self.assertTrue(lease.same_path(target))
            finally:
                lease.close()
            self.assertIn("uid_", recovery_root().as_posix())

    def test_07_agent_surface(self):
        doctor = run_entry("--agent", "doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        info = json.loads(doctor.stdout)
        self.assertEqual(info["schema"], "m4-agent/1")
        self.assertIn(info["status"], ("CONNECTION_REQUIRED", "WAITING_USER"))
        status = run_entry("--agent", "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertEqual(json.loads(status.stdout)["schema"], "m4-agent/1")
        mac_doctor = run_entry("mac-doctor")
        self.assertEqual(mac_doctor.returncode, 0, mac_doctor.stderr)
        env = json.loads(mac_doctor.stdout)
        self.assertTrue(env["capability"]["supported"])
        self.assertEqual(env["capability"]["system"], "Darwin")
        self.assertEqual(env["camera"]["device_operations"], 0)

    def test_08_patches_exact_and_bundled(self):
        sys.path.insert(0, str(PROJECT))
        from mac.patches import PATCHES
        self.assertGreaterEqual(len(PATCHES), 10)
        self.assertTrue((PRODUCT / "mac/entry.py").is_file())
        self.assertTrue((PRODUCT / "mac/mac_provider.py").is_file())
        self.assertFalse((PRODUCT / "app/workflow/win_usb_driver.py").exists())
        self.assertFalse((PRODUCT / "app/driver").exists())
        self.assertFalse(list((PRODUCT / "app").rglob("*.ps1")))
        self.assertFalse(list((PRODUCT / "app").rglob("*.cs")))
        self.assertEqual((PRODUCT / "app/entry.py").read_bytes(),
                         (PROJECT / "mac/entry.py").read_bytes())

    def test_09_app_bundle_metadata(self):
        import plistlib
        plist = PROJECT / "dist/M4相机工具.app/Contents/Info.plist"
        data = plistlib.loads(plist.read_bytes())
        self.assertEqual(data["CFBundleName"], "M4相机工具")
        self.assertEqual(data["CFBundleExecutable"], "launch")
        self.assertEqual(data["CFBundleVersion"], "1.04")
        self.assertIn("NSRemovableVolumesUsageDescription", data)
        launcher = PROJECT / "dist/M4相机工具.app/Contents/MacOS/launch"
        self.assertTrue(launcher.stat().st_mode & 0o111)
        cmd = PROJECT / "dist/M4相机工具.command"
        self.assertTrue(cmd.stat().st_mode & 0o111)
        # GUI must run in the user's Aqua session; admin elevation is on-demand.
        for script in (launcher, cmd):
            text = script.read_text(encoding="utf-8")
            self.assertNotIn("--elevate", text)
            self.assertNotIn("admin.py", text)
            self.assertIn('app/entry.py', text)

    def test_10_fifo_service_host(self):
        """The privileged GUI service host uses FIFOs; verify the stream protocol."""
        folder = Path(tempfile.mkdtemp(prefix="m4-fifo-test-"))
        in_fifo, out_fifo, pid_file = folder / "in.fifo", folder / "out.fifo", folder / "host.pid"
        os.mkfifo(in_fifo, 0o600)
        os.mkfifo(out_fifo, 0o600)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1",
                   M4_TOOL_DATA_ROOT=str(folder / "state"))
        child = subprocess.Popen(
            [str(PYTHON), "-I", "-B", "-u", "-X", "utf8", str(ENTRY), "service-host",
             "--stdin-fifo", str(in_fifo), "--stdout-fifo", str(out_fifo), "--pid-file", str(pid_file)],
            cwd=PRODUCT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        pid_file.write_text(str(child.pid) + "\n", encoding="utf-8")
        try:
            w = os.fdopen(os.open(in_fifo, os.O_WRONLY), "wb", buffering=0)
            r = os.fdopen(os.open(out_fifo, os.O_RDONLY), "rb", buffering=0)
            try:
                ready = json.loads(r.readline().decode("utf-8"))
                self.assertEqual(ready["event"], "ready")
                w.write(b'{"id":"1","cmd":"shutdown"}\n')
                done = json.loads(r.readline().decode("utf-8"))
                self.assertEqual(done["cmd"], "shutdown")
                self.assertTrue(done["ok"])
            finally:
                w.close()
                r.close()
        finally:
            child.wait(timeout=10)
            if child.stdout:
                child.stdout.close()
        self.assertEqual(child.returncode, 0)

    def test_11_applescript_utf8_escaping(self):
        """AppleScript must receive UTF-8 paths, not JSON \\u escapes (-2741)."""
        admin = self._load("admin")
        expected = str(PRODUCT / "mac/admin.py") + ' "q" \\ x'
        command = "printf %s " + shlex.quote(expected)
        literal = admin.applescript_string(command)
        self.assertNotIn("\\u", literal)
        self.assertIn("M4相机工具.app", literal)
        self.assertIn('\\"', literal)
        self.assertIn("\\\\", literal)
        probe = subprocess.run(["osascript", "-e", "do shell script " + literal],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.rstrip("\r\n"), expected)
        # Compile the exact privileged form (without executing / prompting).
        with tempfile.NamedTemporaryFile(suffix=".scpt") as temp:
            compiled = subprocess.run(
                ["osacompile", "-o", temp.name, "-e",
                 "do shell script " + literal + " with administrator privileges"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)

    def test_12_integrity_under_low_fd_limit(self):
        """Terminal default ulimit -n is 256; 495 manifest files must not leak FDs."""
        code = (
            "import resource, sys; "
            "resource.setrlimit(resource.RLIMIT_NOFILE, (96, 96)); "
            "sys.path.insert(0, 'app'); sys.path.insert(0, 'mac'); "
            "import product_integrity; "
            "m = product_integrity.verify_release(); "
            "product_integrity.verify_release(); "
            "print(len(m['files']))"
        )
        p = subprocess.run([str(PYTHON), "-I", "-B", "-u", "-X", "utf8", "-c", code],
                           cwd=PRODUCT, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertGreater(int(p.stdout.strip()), 400)

    def test_13_macos_interface_capture_patch(self):
        auth = (PRODUCT / "app/protocol/auth.py").read_text(encoding="utf-8")
        self.assertIn("from usb_capture import prepare_interface", auth)
        capture = self._load("usb_capture")
        self.assertTrue((PRODUCT / "mac/usb_capture.py").is_file())
        calls = []

        class FakeDev:
            idVendor = 0x054C
            idProduct = 0x0DA5
            bus = 1
            address = 2

            def is_kernel_driver_active(self, intf):
                calls.append(("active", intf))
                return True

            def detach_kernel_driver(self, intf):
                calls.append(("detach", intf))

        capture.unmount_sony_disks = lambda pid=None, recorder=None: ["disk9"]
        self.assertTrue(capture.prepare_interface(FakeDev()))
        self.assertEqual(calls, [("active", 0), ("detach", 0)])
        self.assertFalse(capture.prepare_interface(FakeDev()))

    def test_14_ioresources_diagnostic(self):
        """libusb -99 must surface an actionable macOS USB-authorization hint."""
        auth = (PRODUCT / "app/protocol/auth.py").read_text(encoding="utf-8")
        self.assertLess(auth.index("prepare_interface(dev, recorder)"),
                        auth.index("cfg = dev.get_active_configuration()"))
        self.assertIn("friendly_usb_error(exc)", auth)
        capture = self._load("usb_capture")

        class FakeUSBError(Exception):
            backend_error_code = -99

        friendly = capture.friendly_usb_error(FakeUSBError("Other error"))
        self.assertIsInstance(friendly, RuntimeError)
        self.assertIn("com.apple.security.device.usb", str(friendly))
        self.assertIn("launchctl asuser", str(friendly))
        self.assertNotIn("重启 Mac", str(friendly))
        other = FakeUSBError()
        other.backend_error_code = -7
        self.assertIs(capture.friendly_usb_error(other), other)
        helper = (PRODUCT / "mac/helper.py").read_text(encoding="utf-8")
        self.assertIn('"probe"', helper)
        # A bare claim is not a valid probe: the kernel driver must be detached.
        source = (PRODUCT / "mac/usb_capture.py").read_text(encoding="utf-8")
        self.assertIn("dev.detach_kernel_driver(0)", source)
        self.assertIn("dev.attach_kernel_driver(0)", source)

    def test_15_usb_device_access_authorization(self):
        """macOS 15.3+ needs USB entitlement on Python + GUI-session bootstrap."""
        ent = subprocess.run(["codesign", "-d", "--entitlements", "-", str(PYTHON)],
                             capture_output=True, text=True, timeout=30)
        blob = ent.stdout + ent.stderr
        self.assertEqual(ent.returncode, 0, blob)
        for key in ("com.apple.security.device.usb",
                    "com.apple.security.cs.disable-library-validation",
                    "com.apple.security.cs.allow-dyld-environment-variables"):
            self.assertIn(key, blob, "内嵌 Python 缺少 entitlement: " + key)
        # The outer .app must not be signed with --deep (it strips nested entitlements).
        builder = (PROJECT / "build_mac.py").read_text(encoding="utf-8")
        self.assertNotIn('"--deep"', builder)
        admin = self._load("admin")
        uid = admin.console_uid()
        self.assertIsInstance(uid, int)
        self.assertGreater(uid, 0)
        wrapped = admin.user_session_command("printf %s ok")
        self.assertIn(f"launchctl asuser {uid}", wrapped)
        self.assertIn("/bin/sh -c", wrapped)
        literal = admin.applescript_string(wrapped)
        self.assertNotIn("\\u", literal)
        probe = subprocess.run(["osascript", "-e", "do shell script " + literal],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.rstrip("\r\n"), "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
