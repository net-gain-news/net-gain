"""
One-time (and re-runnable) catch-up: gives every earlier Captivate episode its page on the website as its own address, so a
feed reader's item opens the story instead of the show page. New episodes get theirs when the website step publishes.

    python captivate_links.py [--show-id N]            # shows what it would do, changes nothing
    python captivate_links.py [--show-id N] --apply    # does it, one episode at a time, stops at the first problem
"""
import argparse
import logging
import sys

from captivate_client import CaptivateClient, set_episode_link
from config import load_config
from run_lock import show_lock
from wp_client import WPClient

logger = logging.getLogger("captivate_links")
LOCK_WAIT_SECONDS = 120


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--show-id", type=int, default=0, help="WordPress show id (default: every active show)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    config = load_config()
    wp = WPClient(config["WP_BASE_URL"], config["WP_SERVICE_USERNAME"], config["WP_SERVICE_APP_PASSWORD"])
    captivate = CaptivateClient(config["CAPTIVATE_USER_ID"], config["CAPTIVATE_API_TOKEN"])
    captivate.ensure_authenticated()
    shows = [s for s in wp.get_tick_context() if not args.show_id or s["id"] == args.show_id]
    for show in shows:
        with show_lock(show["id"], wait_seconds=LOCK_WAIT_SECONDS):
            for episode in wp.list_episodes_for_show(show["id"]):
                meta = episode.get("meta", {})
                cap_id = (meta.get("ng_url_captivate") or "").rsplit("/", 1)[-1]
                page = meta.get("ng_url_website") or ""
                if not (cap_id and page):
                    continue
                if not args.apply:
                    print(f"would set {cap_id} -> {page}")
                    continue
                print(f"{cap_id} -> {page}: {set_episode_link(captivate, show['captivate_show_id'], cap_id, page)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
