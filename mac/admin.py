"""macOS administrator authorization for USB device capture.

Windows uses UAC to install a WinUSB INF for VID 054C:0336. macOS has no INF
driver swap: libusb 1.0.30 on Darwin detaches kernel drivers through
``USBDeviceReEnumerate(kUSBReEnumerateCaptureDeviceBit)``, which needs root
(or the restricted ``com.apple.vm.device-access`` entitlement). We request root
once via AppleScript's ``with administrator privileges`` (the macOS counterpart
of UAC) and run the USB service host with that privilege. The GUI itself stays
unprivileged.

macOS 15.3+ adds a USB device-access TCC/System Policy check on
``iokit-open-service IOUSBHostInterface``. A root process spawned directly by
Authorization Services lives in the *system* launchd context, has no Aqua/TCC
responsible process, and silently fails with
``IOCreatePlugInInterfaceForService: out of resources (0xe00002be)`` ->
``LIBUSB_ERROR_OTHER (-99)``. This is the same symptom Apple DTS documents for
launchd daemons (vs. ``sudo`` launched from Terminal). Two things fix it:

* the bundled Python is ad-hoc signed with ``com.apple.security.device.usb``,
  which turns the silent ``System Policy: deny`` into a normal TCC attribution
  request;
* every privileged command is wrapped in ``launchctl asuser <console_uid>`` so
  the root child runs inside the logged-in user's GUI bootstrap and TCC can
  complete the attribution.

Verified on macOS 15.7.9 with an ILCE-7M4: unmount -> detach_kernel_driver ->
claim_interface -> Senser authentication all succeed in that session.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

ADMIN_PROMPT = "M4 相机工具需要管理员授权以捕获 Sony 相机 USB 接口"


class AdminCancelled(RuntimeError):
    """User dismissed the macOS administrator password dialog."""


def is_root() -> bool:
    return os.geteuid() == 0


def osascript_available() -> bool:
    return bool(shutil.which("osascript"))


def applescript_string(value: str) -> str:
    """Quote a string as an AppleScript literal.

    ``json.dumps`` is *not* valid here: AppleScript does not understand ``\\uXXXX``
    escapes, so any non-ASCII path (e.g. ``M4相机工具.app``) causes
    ``syntax error: 预期是 ""，却找到未知的记号。 (-2741)``. AppleScript accepts
    UTF-8 characters directly and only needs backslash, quote and control escapes.
    """
    out = []
    for char in value:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def console_uid() -> int | None:
    """UID of the logged-in GUI user (``stat -f %u /dev/console``)."""
    try:
        out = subprocess.run(["/usr/bin/stat", "-f", "%u", "/dev/console"],
                             capture_output=True, text=True, timeout=5, check=False).stdout.strip()
        uid = int(out)
        return uid if uid > 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def user_session_command(command: str) -> str:
    """Put a privileged command inside the console user's GUI bootstrap.

    Without this, macOS 15.3+ rejects ``IOCreatePlugInInterfaceForService``
    with ``out of resources`` because Authorization Services children have no
    Aqua/TCC responsible process. ``launchctl asuser`` keeps euid 0 while
    switching the Mach bootstrap to the user's GUI session.
    """
    uid = console_uid()
    if uid is None:
        return command
    return f"launchctl asuser {uid} /bin/sh -c {shlex.quote(command)}"


def osascript_admin(command: str, *, timeout: int = 180, prompt: str = ADMIN_PROMPT) -> subprocess.CompletedProcess:
    """Run a shell command under macOS Authorization Services in the GUI session."""
    if not osascript_available():
        raise RuntimeError("系统缺少 osascript，无法请求管理员授权")
    script = f"do shell script {applescript_string(user_session_command(command))} with administrator privileges"
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "").strip()
        if "canceled" in message.lower() or "cancelled" in message.lower() or result.returncode == 128:
            raise AdminCancelled("已取消管理员授权，未对相机或系统做任何更改。")
        raise RuntimeError("管理员授权或 USB 捕获失败：" + message)
    return result


def _shell_env(extra=None) -> str:
    """Pass through only the narrow environment variables the tool needs."""
    keys = ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL",
            "PYTHONUTF8", "PYTHONUNBUFFERED", "M4_TOOL_SOURCE_ROOT",
            "M4_TOOL_DATA_ROOT", "M4_TOOL_SESSION", "M4_MAC_ALLOW_ROOT")
    items = {k: os.environ[k] for k in keys if k in os.environ}
    if extra:
        items.update(extra)
    return " ".join(f"{k}={shlex.quote(str(v))}" for k, v in items.items())


def self_elevate(argv=None, *, timeout=3600) -> int:
    """Re-execute the current CLI entrypoint under admin privileges.

    Returns the child's exit code. Used by ``M4相机工具.command`` so a single
    double-click or CLI invocation can authenticate once and run the full USB
    workflow as root.
    """
    if is_root():
        return 0
    argv = list(sys.argv if argv is None else argv)
    python = shlex.quote(sys.executable)
    script = shlex.quote(str(Path(argv[0]).resolve()))
    args = " ".join(shlex.quote(str(a)) for a in argv[1:])
    command = f"env {_shell_env()} {python} -I -B -u -X utf8 {script} {args}"
    # Forward the child's stdout and exit code through osascript, so CLI
    # invocations such as ``M4相机工具.command --check`` still print JSON.
    sentinel = "__M4_ELEVATED_EXIT__:"
    wrapped = f"({command}); rc=$?; printf '%s%s\\n' {shlex.quote(sentinel)} \"$rc\""
    result = osascript_admin(wrapped, timeout=timeout)
    lines = result.stdout.splitlines()
    exit_code = 0
    if lines and lines[-1].startswith(sentinel):
        try:
            exit_code = int(lines[-1][len(sentinel):])
        except ValueError:
            pass
        lines = lines[:-1]
    text = "\n".join(lines)
    if text:
        print(text)
    return exit_code


class FifoProcess:
    """Minimal Popen-like wrapper for a root child communicating over FIFOs."""

    def __init__(self, folder: Path, *, timeout: float = 30.0):
        self.folder = Path(folder)
        self.pid = None
        self.stdin = None
        self.stdout = None
        self._in_fd = None
        self._out_fd = None
        deadline = time.monotonic() + timeout
        # Order matters: child opens in_fifo (RDONLY) then out_fifo (WRONLY);
        # parent opens in_fifo (WRONLY) then out_fifo (RDONLY).
        in_path, out_path = self.folder / "in.fifo", self.folder / "out.fifo"
        self._in_fd = os.open(str(in_path), os.O_WRONLY)
        self._out_fd = os.open(str(out_path), os.O_RDONLY)
        self.stdin = io.TextIOWrapper(os.fdopen(self._in_fd, "wb", buffering=0),
                                      encoding="utf-8", errors="replace", newline="\n")
        self.stdout = io.TextIOWrapper(os.fdopen(self._out_fd, "rb", buffering=0),
                                       encoding="utf-8", errors="replace", newline="\n")
        pid_file = self.folder / "host.pid"
        while time.monotonic() < deadline:
            if pid_file.exists():
                try:
                    self.pid = int(pid_file.read_text(encoding="utf-8").strip())
                except ValueError:
                    pass
                if self.pid:
                    break
            time.sleep(0.05)
        if not self.pid:
            raise RuntimeError("特权服务进程未写入 PID，请查看 service_host.log")

    def poll(self):
        if self.pid is None:
            return None
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return -1
        except PermissionError:
            return None
        return None

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("等待特权服务进程退出超时")
            time.sleep(0.05)
        return self.poll() or 0

    def terminate(self):
        if self.pid:
            try:
                os.kill(self.pid, 15)
            except ProcessLookupError:
                pass

    def close(self):
        for stream in (self.stdin, self.stdout):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass


def launch_privileged_service_host(root: Path, python: Path, entry: Path, folder: Path,
                                   *, extra_env=None, timeout=180) -> FifoProcess:
    """Start ``entry.py service-host`` as root over a FIFO pair."""
    root, python, entry, folder = Path(root), Path(python), Path(entry), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    in_fifo, out_fifo = folder / "in.fifo", folder / "out.fifo"
    pid_file, err_log = folder / "host.pid", folder / "privileged_host.log"
    for path in (in_fifo, out_fifo, pid_file):
        if path.exists() or path.is_symlink():
            path.unlink()
    os.mkfifo(in_fifo, 0o600)
    os.mkfifo(out_fifo, 0o600)
    env = _shell_env(extra_env)
    command = (
        f"env {env} {shlex.quote(str(python))} -I -B -u -X utf8 "
        f"{shlex.quote(str(entry))} service-host "
        f"--stdin-fifo {shlex.quote(str(in_fifo))} "
        f"--stdout-fifo {shlex.quote(str(out_fifo))} "
        f"--pid-file {shlex.quote(str(pid_file))} "
        f">> {shlex.quote(str(err_log))} 2>&1 < /dev/null &"
    )
    osascript_admin(command, timeout=timeout)
    return FifoProcess(folder)


def run_privileged_helper(helper: Path, *args: str, timeout=120) -> dict:
    """Run ``mac/helper.py`` once as root and parse its JSON result."""
    env = _shell_env()
    command = (
        f"env {env} {shlex.quote(sys.executable)} -I -B -u -X utf8 "
        f"{shlex.quote(str(helper))} " + " ".join(shlex.quote(str(a)) for a in args)
    )
    result = osascript_admin(command, timeout=timeout)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("特权 USB 助手没有返回结果")
    return json.loads(lines[-1])


def main(argv=None) -> int:
    """Standalone entry: ``python -I -B mac/admin.py --elevate <entry.py> [args...]``."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] != "--elevate" or len(argv) < 2:
        print("用法: admin.py --elevate <entry.py> [args...]", file=sys.stderr)
        return 2
    if is_root():
        return 0
    return self_elevate(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
