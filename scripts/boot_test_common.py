"""Shared ownership of disposable boot-test job directories (Linux)."""
from contextlib import contextmanager
import os

@contextmanager
def job_lock(job):
    import fcntl
    fd = os.open(job, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Boot-test job is still running") from error
        yield
    finally:
        os.close(fd)

def remove_work_files(job):
    import shutil
    paths = [job / name for name in ("guest.qcow2", "base.raw", "kit")]
    if any(path.is_symlink() for path in paths):
        raise ValueError("Unexpected symlink in boot-test job")
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
