"""macOS entrypoint for M4 Camera Tool 1.04 (Desktop + AI Agent).

Same command surface as ``app/entry.py`` with Windows driver actions replaced
by macOS USB capture / release helpers.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
os.environ.pop("ZIG_LIB_DIR", None)
for relative in (
    "app", "mac", "vendor/python", "vendor/usb", "vendor/squashfs",
    "vendor/usb", "vendor/sony_pmca", "app/container", "app/provider",
    "app/reader", "app/workflow", "app/ui",
):
    path = ROOT / relative
    if path.is_dir() and str(path) not in sys.path:
        sys.path.insert(0, str(path))

from product_version import VERSION
from product_integrity import verify_release
from platform_info import MAC_BUILD_ID, capability, describe_environment
from operation_session import new_session, ensure_session


def _service_host_streams(arguments):
    """Attach the privileged macOS FIFO pair when launched by mac/admin."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--stdin-fifo", type=Path)
    parser.add_argument("--stdout-fifo", type=Path)
    parser.add_argument("--pid-file", type=Path)
    args, rest = parser.parse_known_args(arguments)
    if rest:
        raise SystemExit("Unsupported service-host arguments: " + repr(rest))
    if args.pid_file is not None:
        args.pid_file.parent.mkdir(parents=True, exist_ok=True)
        args.pid_file.write_text(str(os.getpid()) + "\n", encoding="utf-8")
    if args.stdin_fifo is not None and args.stdout_fifo is not None:
        import io
        in_fd = os.open(str(args.stdin_fifo), os.O_RDONLY)
        out_fd = os.open(str(args.stdout_fifo), os.O_WRONLY)
        sys.stdin = io.TextIOWrapper(os.fdopen(in_fd, "rb", buffering=0), encoding="utf-8", errors="replace")
        sys.stdout = io.TextIOWrapper(os.fdopen(out_fd, "wb", buffering=0), encoding="utf-8", errors="replace", newline="\n")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    verify_release()
    if argv and argv[0] == "--agent":
        argv = ["agent", *argv[1:]]
    if argv:
        action, *arguments = argv
        if action == "agent":
            import agent_api
            return agent_api.main(arguments)
        if action == "agent-worker":
            import agent_api
            source = Path(os.environ["M4_TOOL_SOURCE_ROOT"])
            agent_api.run_worker(agent_api.Store(source), *arguments)
            return 0
        if action == "service-host":
            ensure_session()
            _service_host_streams(arguments)
            import service_session
            return service_session.run_service_host()
        if action == "usb-probe":
            from admin import is_root, run_privileged_helper
            import helper as usb_helper
            parser = argparse.ArgumentParser()
            parser.add_argument("--pid", default="0da5")
            parsed = parser.parse_args(arguments)
            pid = int(parsed.pid, 16)
            if pid not in usb_helper.ALLOWED:
                raise SystemExit("PID 不在 Sony M4 白名单内")
            helper = ROOT / "mac" / "helper.py"
            payload = (usb_helper.probe(pid) if is_root()
                       else run_privileged_helper(helper, "probe", f"{pid:04x}"))
            print(json.dumps(payload, ensure_ascii=False))
            return 0 if payload.get("ok") else 1
        if action in ("usb-capture", "usb-release", "driver-bind", "driver-restore"):
            from admin import is_root
            import helper as usb_helper
            parser = argparse.ArgumentParser()
            parser.add_argument("--pid", default="0da5")
            parser.add_argument("--result", type=Path)
            parser.add_argument("--log", type=Path)
            parsed = parser.parse_args(arguments)
            pid = int(parsed.pid, 16)
            if pid not in usb_helper.ALLOWED:
                raise SystemExit("PID 不在 Sony M4 白名单内")
            if not is_root():
                raise SystemExit("USB 捕获/释放需要管理员权限，请通过 M4相机工具.command 启动")
            try:
                payload = usb_helper.capture(pid) if action in ("usb-capture", "driver-bind") else usb_helper.release(pid)
                result = dict(ok=True, **payload)
            except Exception as error:
                result = dict(ok=False, error=str(error))
            if parsed.result is not None:
                parsed.result.parent.mkdir(parents=True, exist_ok=True)
                parsed.result.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result.get("ok") else 1
        if action.startswith("simple-") or action.startswith("toolbox-"):
            ensure_session()
            cli_action = action[7:] if action.startswith("simple-") else action
            sys.argv = [str(ROOT / "app/workflow/simple_workflow.py"), cli_action, *arguments]
            runpy.run_path(sys.argv[0], run_name="__main__")
            return 0
        if action == "flow-setup":
            ensure_session()
            import wizard
            print(json.dumps(wizard.act("setup"), ensure_ascii=False))
            return 0
        if action == "mac-doctor":
            print(json.dumps(describe_environment(), ensure_ascii=False, indent=2))
            return 0
        if action == "--check":
            print(json.dumps(dict(
                version=VERSION,
                integrity=True,
                device_operations=0,
                platform="macOS",
                mac_build_id=MAC_BUILD_ID,
                capability=capability(),
            ), ensure_ascii=False))
            return 0
        raise SystemExit("Unsupported operation")
    new_session()
    import simple_app
    simple_app.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
