"""
Tags every published episode that has no topic tags yet (entities.py), oldest first so each episode sees the names
earlier ones already settled on. Safe to re-run: episodes that already have tags are skipped unless --force.

  python3 backfill_entities.py SHOW_ID            # preview: prints what it would store
  python3 backfill_entities.py SHOW_ID --apply    # stores the tags
  python3 backfill_entities.py SHOW_ID --apply --force   # re-tag even tagged episodes

Adding only the companies and organizations that are missing (stored tags are never changed or removed):

  python3 backfill_entities.py SHOW_ID --names-only --file names.json           # preview, saved to the file
  python3 backfill_entities.py SHOW_ID --names-only --file names.json --apply   # stores exactly what the file lists
"""

import argparse
import json
import logging
import sys

import anthropic

from anthropic_client import generate as anthropic_generate
from config import load_config
from entities import extract_entities, find_names, known_entity_kinds, name_key, sort_tags
from wp_client import WPClient


def names_preview(generate, show_name, episodes):
    """{episode id (as text): [new tags]}, oldest first so each episode sees the spellings the earlier ones settled on."""
    stored = {e["id"]: (e.get("meta") or {}).get("ng_entities") or [] for e in episodes}
    proposals = {}
    for episode in episodes:
        meta = episode["meta"]
        known = known_entity_kinds([{"id": i, "meta": {"ng_entities": v}} for i, v in stored.items()])
        added = find_names(generate, show_name, meta["ng_script_final"], stored[episode["id"]], known)
        stored[episode["id"]] = stored[episode["id"]] + added
        proposals[str(episode["id"])] = added
        print(f"{meta.get('ng_episode_date')}  episode {episode['id']}: " + (", ".join(f"{t['name']} [{t['kind']}]" for t in added) or "nothing missing"), flush=True)
    return proposals


def names_apply(wp, episodes, proposals):
    for episode in episodes:
        stored = (episode.get("meta") or {}).get("ng_entities") or []
        have = {name_key(t["name"]) for t in stored}
        added = [t for t in proposals.get(str(episode["id"]), []) if name_key(t["name"]) not in have]
        if added:
            wp.update_episode_meta(episode["id"], {"ng_entities": sort_tags(stored + added)})
            print(f"episode {episode['id']}: added {len(added)}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("show_id", type=int)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--names-only", action="store_true")
    ap.add_argument("--file")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)

    config = load_config()
    wp = WPClient(config["WP_BASE_URL"], config["WP_SERVICE_USERNAME"], config["WP_SERVICE_APP_PASSWORD"])
    client = anthropic.Anthropic(api_key=config["ANTHROPIC_API_KEY"], timeout=600.0)
    show = next(s for s in wp.get_tick_context() if s["id"] == args.show_id)

    episodes = wp.list_episodes_for_show(args.show_id)
    episodes = [e for e in episodes if (e.get("meta") or {}).get("ng_website_post_id") and (e.get("meta") or {}).get("ng_script_final")]
    episodes.sort(key=lambda e: (e.get("meta") or {}).get("ng_episode_date") or "")
    if args.names_only:
        if not args.file or args.force:
            ap.error("--names-only needs --file and cannot be combined with --force")
        if args.apply:
            with open(args.file, encoding="utf-8") as handle:
                names_apply(wp, episodes, json.load(handle))
        else:
            proposals = names_preview(lambda **kw: anthropic_generate(client, **kw), show["name"], episodes)
            with open(args.file, "w", encoding="utf-8") as handle:
                json.dump(proposals, handle, ensure_ascii=False, indent=1)
        return 0
    stored = {e["id"]: (e.get("meta") or {}).get("ng_entities") or [] for e in episodes}
    if args.force:
        stored = {i: [] for i in stored}      # a full re-tag starts from nothing, so the old names cannot steer the new ones

    failures = 0
    for episode in episodes:
        meta = episode["meta"]
        if stored[episode["id"]] and not args.force:
            continue
        known = known_entity_kinds([{"id": i, "meta": {"ng_entities": v}} for i, v in stored.items() if i != episode["id"]])
        report = {}
        try:
            entities = extract_entities(lambda **kw: anthropic_generate(client, **kw), show["name"],
                                        meta.get("ng_episode_date", ""), meta["ng_script_final"], known, report=report)
        except Exception as exc:
            failures += 1
            print(f"{meta.get('ng_episode_date')}  episode {episode['id']}: FAILED ({exc})")
            continue
        stored[episode["id"]] = entities
        print(f"{meta.get('ng_episode_date')}  episode {episode['id']}:")
        for e in entities:
            print(f"    [{e['kind']}] {e['name']}" + (f" (in {e['parent']})" if e.get("parent") else "") + f" - {e['note']}")
        for name, why in report.get("dropped", []):
            print(f"    dropped {name!r}: {why}")
        if report.get("scanned"):
            print(f"    added by the name scan: {', '.join(report['scanned'])}")
        if args.apply:
            wp.update_episode_meta(episode["id"], {"ng_entities": entities})
    print("\nstored" if args.apply else "\nPREVIEW ONLY (nothing stored; add --apply)", f"- {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
