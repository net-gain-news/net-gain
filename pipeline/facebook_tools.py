"""
Operator tools for posting to Facebook Pages (2026-12-29). Run from the pipeline folder on the server:

  venv/bin/python facebook_tools.py connect        asks for the app ID, the app secret and a token from Meta's Graph API
                                                   Explorer, then saves each Page's posting token. Nothing you type is kept.
  venv/bin/python facebook_tools.py status         lists the Pages saved
  venv/bin/python facebook_tools.py check PAGE_ID  reads that Page's name with its saved token (posts nothing)

The Explorer token needs pages_show_list, pages_read_engagement and pages_manage_posts, and lasts an hour or two, so run
connect soon after generating it.
"""

import getpass
import sys
from datetime import datetime, timezone

import facebook_token
from facebook_token import FacebookAuthError

NEEDED_SCOPE = "pages_manage_posts"


def _when(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d") if stamp else "never"


def describe(record):
    lines = []
    for page_id, page in record["pages"].items():
        line = f"{page.get('name') or '(no name)'}  -  Page ID {page_id}  -  token expires: {_when(page.get('expires_at'))}"
        if page.get("data_access_expires_at"):
            line += f", data access until {_when(page['data_access_expires_at'])}"
        if NEEDED_SCOPE not in (page.get("scopes") or []):
            line += f"  -  WARNING: {NEEDED_SCOPE} was not granted"
        lines.append(line)
    return "\n".join(lines)


def cmd_connect():
    app_id = input("App ID: ").strip()
    app_secret = getpass.getpass("App secret (hidden): ").strip()
    user_token = getpass.getpass("Token from Graph API Explorer (hidden): ").strip()
    if not app_id or not app_secret or not user_token:
        sys.exit("All three are needed. Nothing was saved.")
    try:
        record = facebook_token.connect(app_id, app_secret, user_token)
    except FacebookAuthError as exc:
        sys.exit(f"{exc}\nNothing was saved.")
    facebook_token.save_token(record)
    print("\nSaved:\n" + describe(record))


def cmd_status():
    record = facebook_token.load_token()
    print(describe(record) if record else "No Facebook Page is connected.")


def cmd_check(page_id):
    record = facebook_token.load_token()
    page = (record or {}).get("pages", {}).get(str(page_id))
    if not page:
        sys.exit("No saved token for that Page ID.")
    try:
        reply = facebook_token.graph_get(str(page_id), {"fields": "name", "access_token": page["access_token"]})
    except FacebookAuthError as exc:
        sys.exit(str(exc))
    print("Reached the Page:", reply.get("name", "(no name)"))


def main(argv):
    command, args = (argv[1], argv[2:]) if len(argv) > 1 else ("", [])
    if command == "connect":
        cmd_connect()
    elif command == "status":
        cmd_status()
    elif command == "check" and args:
        cmd_check(args[0])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
