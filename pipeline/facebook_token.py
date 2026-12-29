"""
The Facebook Page tokens the pipeline posts with (2026-12-29).

A token generated in Meta's Graph API Explorer lasts an hour or two. It is traded once for a long-lived one, and that one
for each Page's own token, which has no expiry date. Only the Page tokens are saved, in pipeline/.state/facebook-token.json
(not in git, readable only by the account). The app secret and the other tokens are never written anywhere.

Errors never carry the request's address: it holds the secret and the tokens.
"""

import json
import os
import tempfile
import time

import requests

STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".state", "facebook-token.json")
DEFAULT_VERSION = "v27.0"
UA = {"User-Agent": "NetGainStudio-Pipeline/1.0 (+https://netgain.news)"}


class FacebookAuthError(RuntimeError):
    pass


def graph_url(path):
    return f"https://graph.facebook.com/{os.environ.get('FACEBOOK_API_VERSION') or DEFAULT_VERSION}/{path.lstrip('/')}"


def graph_get(path, params):
    """The decoded reply to one Graph API read, or FacebookAuthError."""
    try:
        response = requests.get(graph_url(path), params=params, headers=UA, timeout=30)
        body = response.json()
    except requests.RequestException as exc:
        raise FacebookAuthError(f"Could not reach Facebook ({type(exc).__name__}).") from None
    except ValueError:
        raise FacebookAuthError("Facebook's reply could not be read.") from None
    error = body.get("error") if isinstance(body, dict) else None
    if error or response.status_code != 200:
        error = error if isinstance(error, dict) else {}
        raise FacebookAuthError(f"Facebook refused (code {error.get('code', response.status_code)}): {str(error.get('message', ''))[:300]}")
    return body


def connect(app_id, app_secret, user_token, now=None):
    """Trades a short-lived user token for the tokens of the Pages it manages and returns the record to save."""
    long_lived = graph_get("oauth/access_token", {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": user_token,
    }).get("access_token")
    if not long_lived:
        raise FacebookAuthError("Facebook's reply had no long-lived token.")

    listed = graph_get("me/accounts", {"access_token": long_lived, "fields": "id,name,access_token,tasks", "limit": 100}).get("data") or []
    pages = {}
    for page in listed:
        if not page.get("id") or not page.get("access_token"):
            continue
        details = graph_get("debug_token", {"input_token": page["access_token"], "access_token": f"{app_id}|{app_secret}"}).get("data") or {}
        pages[str(page["id"])] = {
            "name": page.get("name", ""),
            "access_token": page["access_token"],
            "tasks": page.get("tasks") or [],
            "scopes": details.get("scopes") or [],
            "expires_at": details.get("expires_at") or 0,
            "data_access_expires_at": details.get("data_access_expires_at") or 0,
        }
    if not pages:
        raise FacebookAuthError(
            "Facebook listed no Pages for that token. Generate it again, tick the Pages when asked, and if the Pages belong to a "
            "business portfolio add the business_management permission too."
        )
    return {"app_id": str(app_id), "obtained_at": now if now is not None else time.time(), "pages": pages}


def load_token(path=None):
    """The saved record, or None when there is none (or it cannot be read)."""
    try:
        with open(path or STATE_PATH) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("pages"), dict) or not data["pages"]:
        return None
    return data


def save_token(record, path=None):
    path = path or STATE_PATH
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(handle, "w") as out:
            json.dump(record, out)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
