"""Cross-session recovery coordination; completed UI history remains session-local.

macOS port of the upstream Windows ProgramData/SID + msvcrt registry:
state lives in the verified runtime data root (outside the protected snapshot),
scoped by uid, and guarded by fcntl.flock.
"""
from contextlib import contextmanager
from pathlib import Path
import fcntl
import os
import threading

_held = threading.local()
ROOT = Path(__file__).resolve().parents[2]


def user_sid():
    return "uid_" + str(os.getuid())


def recovery_root():
    from data_paths import data_root
    return data_root(ROOT) / "recovery" / user_sid() / "operations"


@contextmanager
def request_guard(folder=None):
    folder = Path(folder) if folder is not None else recovery_root()
    key = str(folder.resolve())
    active = getattr(_held, "active", None)
    if active and active[0] == key:
        yield
        return
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "request.lock"
    with path.open("a+b") as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("另一个相机请求仍在处理，请稍候再核对。") from error
        _held.active = (key, handle)
        try:
            yield
        finally:
            _held.active = active
            handle.seek(0)
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
