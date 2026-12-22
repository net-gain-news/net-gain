"""
Holds a script that has been written until the site has recorded it, so a slow or failing site never causes a second one
to be written (each costs about a million input tokens and would replace the first).

One JSON file per episode under pipeline/.state/held-scripts/ (not in git). A missing or unreadable file reads as "no
script held".
"""
import json
import os
import tempfile
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent / ".state" / "held-scripts"


def _path(episode_id, directory=None):
    return Path(directory or DEFAULT_DIR) / f"{int(episode_id)}.json"


def hold(episode_id, draft, forced_ids=(), directory=None):
    """
    Keeps the draft. `forced_ids` are the Regenerate requests it was written for. Raises OSError if the file cannot be
    written (the caller decides what that means).
    """
    path = _path(episode_id, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({"draft": draft, "forced_ids": list(forced_ids)}, out)
        os.replace(temporary, str(path))
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def held(episode_id, forced_ids=(), directory=None):
    """
    The held draft, or None. Also None when a Regenerate request is waiting that the held draft was not written for: the
    operator has asked for a new one.
    """
    try:
        with open(_path(episode_id, directory), encoding="utf-8") as source:
            data = json.load(source)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("draft"):
        return None
    if set(forced_ids) - set(data.get("forced_ids") or []):
        return None
    return data["draft"]


def release(episode_id, directory=None):
    """Forgets the draft once the site has it. Never raises."""
    try:
        _path(episode_id, directory).unlink()
    except OSError:
        pass
