"""The server keeps copies of the site's pages; clear them once after something visitors see has changed."""

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger("net_gain.site_cache")

STATE_PATH = Path(__file__).resolve().parent / ".state" / "site-changed-at"
PURGE = ["uapi", "--output=json", "NginxCaching", "clear_cache"]


def purge_if_changed(shows, path=STATE_PATH, run=subprocess.run):
    """True when the copies were cleared. The site's change time is remembered only after a clear that worked."""
    stamp = max((str(show.get("site_changed_at") or "") for show in shows), default="")
    if not stamp:
        return False
    try:
        if path.read_text().strip() == stamp:
            return False
    except OSError:
        pass
    try:
        result = run(PURGE, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Could not clear the page copies: %s", exc)
        return False
    if result.returncode or '"status":1' not in (result.stdout or "").replace(" ", ""):
        logger.warning("Clearing the page copies did not report success.")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stamp)
    logger.info("Cleared the server's page copies after a change to the site.")
    return True
