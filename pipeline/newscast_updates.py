"""
Sends an editor's changes on to the services a newscast is already published on (2026-12-28).

The rule is the editor's: only what was changed is sent. Each function reads what the service holds now, replaces just
the fields named, and writes that back, so nothing else there is altered (including anything edited on the service itself).
Nothing is ever regenerated here, and no new episode, video or post is ever created.
"""

import json
import logging
import re

import youtube_client as yt
from audio_replacement import captivate_episode_id
from captivate_client import episode_update_payload, secure_show_ad_slots, unwrap_episode
from entities import KINDS, known_entity_kinds
from linkedin_post import escape_commentary, hashtag_markup

logger = logging.getLogger("net_gain.newscast_updates")

_HASHTAG_MARKUP = re.compile(r"\{hashtag\|\\#\|([A-Za-z0-9_]+)\}")
_MENTION_MARKUP = re.compile(r"@\[((?:\\.|[^\]\\])*)\]\(urn:li:organization:\d+\)")
_PLAIN_HASHTAG = re.compile(r"(?<![^\s])\\#([A-Za-z0-9]+(?:\\_[A-Za-z0-9]+)*)")
_ESCAPED = re.compile(r"\\([\\|{}@\[\]()<>#*_~])")


# --- LinkedIn's own text format <-> the plain text an editor sees ---------------------------------------------------------

def plain_from_commentary(commentary):
    """The post as it reads: hashtag and mention markup become #word and @Name, and escaping is removed."""
    text = _HASHTAG_MARKUP.sub(lambda m: "\\#" + m.group(1), commentary or "")
    text = _MENTION_MARKUP.sub(lambda m: "\\@" + m.group(1), text)
    return _ESCAPED.sub(r"\1", text)


def commentary_from_plain(text, sponsor=None):
    """The editor's plain text in LinkedIn's format: #words are real hashtags, and @Sponsor is a real tag of its page."""
    out = escape_commentary((text or "").replace("\r\n", "\n").strip())
    out = _PLAIN_HASHTAG.sub(lambda m: hashtag_markup(m.group(1).replace("\\_", "_")), out)
    sponsor = sponsor or {}
    name = " ".join(str(sponsor.get("name") or "").split())
    try:
        page_id = int(sponsor.get("page_id") or 0)
    except (TypeError, ValueError):
        page_id = 0
    if name and page_id > 0:
        marker = escape_commentary("@" + name)
        out = out.replace(marker, f"@[{escape_commentary(name)}](urn:li:organization:{page_id})", 1)
    return out


# --- the services ---------------------------------------------------------------------------------------------------------

def update_captivate(captivate, show, meta, fields, shownotes, art_url):
    cap_id = captivate_episode_id(meta)
    if not cap_id:
        raise RuntimeError("The episode has no Captivate address.")
    captivate.ensure_authenticated()
    before = unwrap_episode(captivate.get_episode(cap_id))
    payload = episode_update_payload(before, show["captivate_show_id"], before["media_id"])
    if "title" in fields:
        payload["title"] = meta["ng_meta_captivate_title"]
    if "notes" in fields:
        payload["shownotes"] = shownotes
    if "picture" in fields and art_url:
        payload["episode_art"] = art_url
    captivate.update_episode(cap_id, payload)
    after = unwrap_episode(captivate.get_episode(cap_id))
    moved = [key for key in ("media_id", "status", "episode_number") if before.get(key) != after.get(key)]
    if moved:
        raise RuntimeError(f"Captivate changed {', '.join(moved)} during the update; check the episode there.")
    if "title" in fields and after.get("title") != payload["title"]:
        raise RuntimeError(f"Captivate still shows the title {after.get('title')!r}.")
    problems = secure_show_ad_slots(captivate, show["captivate_show_id"], cap_id)
    if problems:
        raise RuntimeError("Updated, but the ad slots need checking: " + "; ".join(problems))


def youtube_service(wp, show):
    service = yt.build_service(wp.get_youtube_access_token(show["id"])["access_token"])
    if yt.get_own_channel_id(service) != show.get("youtube_channel_id"):
        raise RuntimeError("The YouTube connection's channel does not match this show's stored channel; nothing was changed.")
    return service


def _snippet(current, changes):
    """videos.update replaces the whole snippet, so everything writable is resent as YouTube holds it, plus the changes."""
    snippet = {
        "title": current.get("title", ""), "description": current.get("description", ""), "tags": current.get("tags", []),
        "categoryId": current.get("categoryId", "25"),
    }
    for key in ("defaultLanguage", "defaultAudioLanguage"):
        if current.get(key):
            snippet[key] = current[key]
    snippet.update(changes)
    return snippet


def update_youtube_video(service, video_id, changes, thumbnail_path=None):
    if changes:
        current = yt.get_video_snippet(service, video_id)
        if current is None:
            raise RuntimeError(f"YouTube video {video_id} was not found.")
        yt.update_video_snippet(service, video_id, _snippet(current, changes))
    if thumbnail_path:
        yt.set_thumbnail(service, video_id, str(thumbnail_path))


def youtube_changes(meta, fields, description):
    changes = {}
    if "title" in fields:
        changes["title"] = meta["ng_meta_youtube_title"]
    if "description" in fields:
        changes["description"] = description
    if "tags" in fields:
        changes["tags"] = meta.get("ng_meta_youtube_tags") or []
    return changes


def clip_changes(meta, fields):
    """{video_id: (snippet changes, picture wanted)} from fields like "abc123:title"."""
    try:
        clips = {c["video_id"]: c for c in json.loads(meta.get("ng_youtube_clips") or "[]")}
    except (ValueError, KeyError, TypeError):
        clips = {}
    out = {}
    for field in fields:
        video_id, _, name = str(field).partition(":")
        if video_id not in clips:
            continue
        changes, picture = out.get(video_id, ({}, False))
        if name == "picture":
            picture = True
        elif name in ("title", "description", "tags"):
            changes[name] = clips[video_id].get(name, [] if name == "tags" else "")
        out[video_id] = (changes, picture)
    return out


# --- the type of a tag an editor typed in ---------------------------------------------------------------------------------

_KIND_SCHEMA = {
    "type": "object",
    "properties": {"tags": {"type": "array", "items": {
        "type": "object",
        "properties": {"name": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)}},
        "required": ["name", "kind"],
        "additionalProperties": False,
    }}},
    "required": ["tags"],
    "additionalProperties": False,
}


def tag_kinds(wp, anthropic_generate, show, episode_id, fields):
    """{term_id: kind} for fields like "123:Chegg": the type used before on this show, else one the model gives."""
    wanted = {}
    for field in fields:
        term_id, _, name = str(field).partition(":")
        wanted[term_id] = name
    known = known_entity_kinds(wp.list_episodes_for_show(show["id"]), exclude_id=episode_id)
    by_lower = {name.lower(): kind for name, kind in known.items() if kind in KINDS}
    out = {term_id: by_lower[name.lower()] for term_id, name in wanted.items() if name.lower() in by_lower}
    unknown = [name for term_id, name in wanted.items() if term_id not in out]
    if unknown:
        answer = json.loads(anthropic_generate(
            system="Say what each tag on an education-technology newscast names: a company (a business), an organization "
                   "(a school district, university, agency, association or nonprofit), a place, or a topic (a subject).",
            user_content="\n".join(unknown), tools=[], response_schema=_KIND_SCHEMA,
        ))
        given = {t["name"].lower(): t["kind"] for t in answer.get("tags", [])}
        for term_id, name in wanted.items():
            if term_id not in out:
                out[term_id] = given.get(name.lower(), "organization")
    return out
