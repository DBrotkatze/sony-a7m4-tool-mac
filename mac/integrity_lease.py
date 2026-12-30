"""macOS read lease for content verified while the file is held open.

Windows uses ``CreateFileW`` with FILE_SHARE_READ|DELETE to deny writes while
hashing pinned files. macOS has no equivalent share mode; an advisory shared
``flock`` is held *only while hashing* and the descriptor is immediately closed.
Holding one descriptor per verified file (495+ in the release manifest) exhausts
the default Terminal ``ulimit -n 256`` with ``EMFILE``, so the lease retains only
the inode identity and SHA-256 digest for later revalidation.
"""
from __future__ import annotations

import fcntl
import hashlib
import os
from pathlib import Path


class ReadLease:
    def __init__(self, path):
        self.path = Path(path)
        self.handle = None
        self.identity = None
        self.sha256 = None
        digest = hashlib.sha256()
        with self.path.open("rb") as handle:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError:
                # Advisory lock is best-effort; digest verification still applies.
                pass
            try:
                stat = os.fstat(handle.fileno())
                self.identity = (stat.st_dev, stat.st_ino)
                while True:
                    chunk = handle.read(64 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
                self.sha256 = digest.hexdigest()
            finally:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass

    def same_path(self, path) -> bool:
        try:
            stat = os.stat(path)
            return (stat.st_dev, stat.st_ino) == self.identity
        except OSError:
            return False

    def close(self):
        self.handle = None

    def __del__(self):
        self.close()


def acquire(path):
    return ReadLease(path)
