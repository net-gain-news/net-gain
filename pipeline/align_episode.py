"""
Operator tool: work out where each story starts in an episode's audio and print the chapters, changing nothing unless asked.

    python align_episode.py <show_id> <episode_id>             print the chapters (or why there are none)
    python align_episode.py <show_id> <episode_id> --store     also save them on the episode (ng_chapters)

Needs Cloud Speech-to-Text switched on for the Google Cloud project (audio_alignment.py). Written 2026-12-01.
"""
import argparse
import json
import logging
import sys

from audio_alignment import AlignmentError, chapters_for_episode, chapters_text
from config import load_config
from video_composition import ffmpeg_path
from wp_client import WPClient


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("show_id", type=int)
    ap.add_argument("episode_id", type=int)
    ap.add_argument("--store", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    config = load_config()
    wp = WPClient(config["WP_BASE_URL"], config["WP_SERVICE_USERNAME"], config["WP_SERVICE_APP_PASSWORD"])
    show = next(s for s in wp.get_tick_context() if s["id"] == args.show_id)
    meta = wp.get_episode(args.episode_id).get("meta", {})
    try:
        chapters = chapters_for_episode(wp, config, show["name"], meta, ffmpeg_path())
    except AlignmentError as exc:
        print(f"NO CHAPTERS: {exc}")
        return 1
    print(chapters_text(chapters))
    if args.store:
        wp.update_episode_meta(args.episode_id, {"ng_chapters": json.dumps([[c[0], c[1], c[2]] for c in chapters]), "ng_chapters_note": ""})
        print("(stored on the episode)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
