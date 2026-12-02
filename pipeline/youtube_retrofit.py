"""
Operator tool: give the most-viewed existing YouTube videos the current title/description/tag rules (youtube_copy.py),
edited in place (same video, same URL, no re-upload, thumbnail untouched).

    python youtube_retrofit.py <show_id>                          preview the top 10 by views: prints before and after, changes nothing
    python youtube_retrofit.py <show_id> --top 5                  a different number
    python youtube_retrofit.py <show_id> --episodes 748 755       only these episodes (WordPress ids)
    python youtube_retrofit.py <show_id> --apply                  make the changes
        --backup-dir DIR                                          where the old copy of each video is saved first (default ~/backups)

Written 2026-12-01. Safeguards, because this edits public videos:
- a preview is the default; --apply is required to change anything;
- a video whose live title or description no longer matches what the pipeline stored was edited by hand and is SKIPPED
  (an editor's work is never overwritten);
- the new copy must pass youtube_copy.youtube_copy_problems and the pre-publish checklist, or the video is skipped;
- the old snippet is written to a JSON backup before each edit, and each edit is read back from YouTube afterwards;
- the episode's stored ng_meta_youtube_* values are updated to match, so a later republish does not undo it.
"""
import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime

import anthropic

import youtube_client as yt
from config import load_config
from metadata_generation import generate_metadata_for_episode
from text_rules import machine_safe
from tick import (
    anthropic_generate,
    build_final_youtube_description,
    evaluate_youtube_checklist,
    youtube_hashtags_for,
)
from wp_client import WPClient
from youtube_copy import youtube_copy_problems

logger = logging.getLogger("net_gain.youtube_retrofit")

READ_BACK_ATTEMPTS = 6
READ_BACK_WAIT_SECONDS = 5


def _same(a, b):
    """Titles/descriptions compared the way YouTube stores them: ignoring the house non-breaking hyphen and trailing space."""
    return machine_safe((a or "").strip()) == machine_safe((b or "").strip())


def was_edited_by_hand(current, meta):
    """
    True when the live video no longer matches what the pipeline stored for it, so someone changed it afterwards.
    The live description is the stored AI text plus the link, footer and so on, so it is compared by its start.
    """
    if not _same(current.get("title"), meta.get("ng_meta_youtube_title")):
        return True
    stored = (meta.get("ng_meta_youtube_description") or "").strip()
    return bool(stored) and not machine_safe((current.get("description") or "").strip()).startswith(machine_safe(stored[:80]))


def choose_episodes(episodes, views, top, only=None):
    """[(episode, views)] for episodes that have a YouTube video: the chosen ones, or the `top` most viewed."""
    with_video = [e for e in episodes if (e.get("meta") or {}).get("ng_youtube_video_id")]
    if only:
        chosen = [e for e in with_video if e["id"] in set(only)]
    else:
        chosen = with_video
    ranked = sorted(chosen, key=lambda e: views.get(e["meta"]["ng_youtube_video_id"], -1), reverse=True)
    if not only:
        ranked = ranked[:top]
    return [(e, views.get(e["meta"]["ng_youtube_video_id"], 0)) for e in ranked]


def plan_for(current, meta, show, generated, thumbnail_bytes):
    """
    What to do with one video: {"skip": reason} or {"title", "description", "tags"} to send. Pure: no network.
    `generated` is the freshly generated metadata dict; only its youtube_* fields are used.
    """
    if current is None:
        return {"skip": "the video was not found on YouTube"}
    if was_edited_by_hand(current, meta):
        return {"skip": "its live title or description was edited by hand; left alone"}
    problems = youtube_copy_problems(generated)
    if problems:
        return {"skip": "the new copy still breaks a rule: " + "; ".join(f"{k} {v}" for k, vs in problems.items() for v in vs)}
    title = generated["youtube_title"].strip()
    tags = generated.get("youtube_tags") or []
    description = build_final_youtube_description(
        generated["youtube_description"], meta.get("ng_url_website", ""), show.get("youtube_description_boilerplate", ""),
        youtube_hashtags_for(show, meta),
    )
    failures = evaluate_youtube_checklist(title, description, tags, thumbnail_bytes, show["name"])
    if failures:
        return {"skip": "it fails the pre-publish checklist: " + "; ".join(failures)}
    return {"title": title, "description": description, "tags": tags}


def apply_plan(service, video_id, current, plan, backup_path, sleep=time.sleep):
    """Backs up the old snippet, sends the new one, reads it back. Raises if YouTube does not show the new title."""
    with open(backup_path, "w") as handle:
        json.dump({"video_id": video_id, "saved_at": datetime.now().isoformat(), "old_snippet": current}, handle, indent=2)
    snippet = {
        "title": plan["title"], "description": plan["description"], "tags": plan["tags"],
        "categoryId": current.get("categoryId", "25"),
        "defaultLanguage": current.get("defaultLanguage", "en"),
        "defaultAudioLanguage": current.get("defaultAudioLanguage", "en"),
    }
    yt.update_video_snippet(service, video_id, snippet)
    after = None
    for attempt in range(READ_BACK_ATTEMPTS):     # YouTube's own reads can lag a write by several seconds
        after = yt.get_video_snippet(service, video_id)
        if (after or {}).get("title") == plan["title"]:
            return
        if attempt < READ_BACK_ATTEMPTS - 1:
            sleep(READ_BACK_WAIT_SECONDS)
    raise RuntimeError(f"YouTube title is still {(after or {}).get('title')!r} after {READ_BACK_ATTEMPTS} reads, expected {plan['title']!r}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("show_id", type=int)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--episodes", type=int, nargs="*", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backup-dir", default=os.path.expanduser("~/backups"))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    config = load_config()
    wp = WPClient(config["WP_BASE_URL"], config["WP_SERVICE_USERNAME"], config["WP_SERVICE_APP_PASSWORD"])
    client = anthropic.Anthropic(api_key=config["ANTHROPIC_API_KEY"], timeout=600.0)
    show = next(s for s in wp.get_tick_context() if s["id"] == args.show_id)
    service = yt.build_service(wp.get_youtube_access_token(show["id"])["access_token"])
    if yt.get_own_channel_id(service) != show.get("youtube_channel_id"):
        print("The YouTube connection's channel does not match this show's stored channel; refusing.")
        return 1

    episodes = wp.list_episodes_for_show(show["id"])
    views = yt.get_view_counts(service, [(e.get("meta") or {}).get("ng_youtube_video_id") for e in episodes])
    chosen = choose_episodes(episodes, views, args.top, args.episodes)
    print(f"{'APPLYING to' if args.apply else 'PREVIEW of'} {len(chosen)} video(s); nothing is changed without --apply.\n")
    if args.apply:
        os.makedirs(args.backup_dir, exist_ok=True)

    changed = skipped = 0
    for episode, view_count in chosen:
        meta = wp.get_episode(episode["id"]).get("meta", {})
        video_id = meta["ng_youtube_video_id"]
        print("=" * 100)
        print(f"Episode {episode['id']} ({meta.get('ng_episode_date')}), {view_count} views, https://www.youtube.com/watch?v={video_id}")
        current = yt.get_video_snippet(service, video_id)
        if current is None or was_edited_by_hand(current, meta):
            plan = plan_for(current, meta, show, {}, b"")
        else:
            generated = generate_metadata_for_episode(
                lambda **kw: anthropic_generate(client, **kw), show["name"], meta.get("ng_episode_date", ""),
                meta.get("ng_script_final", ""), recent_titles=None,
            )
            thumbnail = wp.download_binary(wp.get_attachment_url(meta["ng_image_16x9_id"]))
            plan = plan_for(current, meta, show, generated, thumbnail)
        if "skip" in plan:
            skipped += 1
            print(f"SKIPPED: {plan['skip']}")
            continue
        print(f"TITLE   was: {current.get('title')}\n        now: {plan['title']}")
        print(f"TAGS    was: {current.get('tags')}\n        now: {plan['tags']}")
        print("DESCRIPTION was:\n" + (current.get("description") or "") + "\n\nDESCRIPTION now:\n" + plan["description"])
        if args.apply:
            backup = os.path.join(args.backup_dir, f"youtube-retrofit-{video_id}-{datetime.now():%Y%m%d%H%M%S}.json")
            apply_plan(service, video_id, current, plan, backup)
            wp.update_episode_meta(episode["id"], {
                "ng_meta_youtube_title": plan["title"],
                "ng_meta_youtube_description": generated["youtube_description"],
                "ng_meta_youtube_tags": plan["tags"],
            })
            changed += 1
            print(f"APPLIED (old copy saved to {backup})")
    print(f"\nDone: {changed} changed, {skipped} skipped, {len(chosen) - changed - skipped} previewed only.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
