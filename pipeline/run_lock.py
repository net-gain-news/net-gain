"""
One background-job pass per show at a time. Cron starts the job every minute, so a pass that is still working (a long
script, a slow upload) must make the next one step aside instead of racing it: two passes both seeing an episode as
unpublished would create it twice on Captivate. The lock is a kernel `flock` on a file, which the system releases the
moment the holding process ends, however it ends - there is no stale lock to clear by hand.

The same kind of lock also keeps the passes from piling up on a slow site (see "asking the site" below).
"""
import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path

LOCK_DIR = Path(__file__).resolve().parent / ".locks"


class ShowBusy(Exception):
    """Another pass holds this show's lock. `held_seconds` is how long it has held it, if known."""

    def __init__(self, show_id, held_seconds=None):
        super().__init__(f"Show {show_id} is being processed by another run.")
        self.show_id = show_id
        self.held_seconds = held_seconds


def _held_seconds(fd):
    try:
        started = float(os.pread(fd, 64, 0).decode().strip() or 0)
    except (OSError, ValueError):
        return None
    return max(0.0, time.time() - started) if started else None


@contextmanager
def _exclusive(filename, busy, wait_seconds=0, directory=None):
    """Hold the named lock file for the block; raise `busy` (an exception built from the holder's age) if it can't be had."""
    directory = Path(directory) if directory else LOCK_DIR
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(directory / filename), os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + max(0, wait_seconds)
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                held = _held_seconds(fd)
                os.close(fd)
                raise busy(held)
            time.sleep(1)
    try:
        os.ftruncate(fd, 0)
        os.pwrite(fd, str(time.time()).encode(), 0)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock


@contextmanager
def show_lock(show_id, wait_seconds=0, directory=None):
    """Hold the show's lock for the block; raise ShowBusy if it can't be had within `wait_seconds`."""
    show_id = int(show_id)
    with _exclusive(f"show-{show_id}.lock", lambda held: ShowBusy(show_id, held), wait_seconds, directory):
        yield


# --- asking the site for the list of shows -----------------------------------------------------------------------------
#
# Every pass begins by asking netgain.news what is due. That request retries for up to about 2.5 minutes, and cron starts
# a pass every minute, so while the site is slow or down the passes pile up, each one repeating the same request and
# adding to the load on a server that is already struggling (2026-12-01: load near 50 on 12 CPUs). The show locks above do
# not help, because this request comes before them. So: one pass at a time asks (the others step aside), and after a
# failed ask the next pass waits a short while before trying again.

FETCH_BACKOFF_SECONDS = 60
FETCH_FAILURE_PATH = Path(__file__).resolve().parent / ".state" / "context-failed-at"


class FetchBusy(Exception):
    """Another pass is already asking the site for the list of shows."""

    def __init__(self, held_seconds=None):
        super().__init__("Another run is already asking the site what is due.")
        self.held_seconds = held_seconds


@contextmanager
def fetch_lock(directory=None):
    """Hold the one place in line for asking the site what is due; raise FetchBusy if another pass has it."""
    with _exclusive("site-fetch.lock", FetchBusy, 0, directory):
        yield


def note_fetch_failed(path=None, now=None):
    """Remembers when the site last failed to answer. Never raises: this is bookkeeping, not worth failing a pass over."""
    path = Path(path) if path else FETCH_FAILURE_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(now if now is not None else time.time()))
    except OSError:
        pass


def clear_fetch_failure(path=None):
    path = Path(path) if path else FETCH_FAILURE_PATH
    try:
        path.unlink()
    except OSError:
        pass


def fetch_backoff_remaining(path=None, now=None, seconds=FETCH_BACKOFF_SECONDS):
    """Seconds left before the site should be asked again after a failure; 0 when nothing recent (or nothing readable)."""
    path = Path(path) if path else FETCH_FAILURE_PATH
    try:
        failed_at = float(path.read_text().strip())
    except (OSError, ValueError):
        return 0.0
    now = now if now is not None else time.time()
    if failed_at > now:  # a clock that went backwards must never lock the pipeline out
        return 0.0
    return max(0.0, failed_at + seconds - now)
