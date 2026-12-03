"""
One short YouTube video per news story, cut from the episode and titled by the story's own named company or place.

Plan of 2026-12-01: YouTube search rewards a video that is about one named thing, and the channel's best performers were all
single-story breach reports. Each clip is that story's audio, over the episode's own picture, with its own title,
description and tags, and a link to the full episode. The cut points come from audio_alignment.py (where each story starts and
ends), so clips exist only for episodes whose timing was found reliably.

Dark by default (config YOUTUBE_CLIPS_SHOWS), and never allowed to hold up or fail the full episode.
"""
import json
import logging
import re
import subprocess

from text_rules import K12_PROMPT_RULE
from youtube_copy import hashtag_line, youtube_copy_problems

logger = logging.getLogger("net_gain.youtube_clips")

MAX_CLIPS_PER_EPISODE = 4   # the daily upload quota is 10,000 units and an upload costs about 1,650: the episode plus four clips fits
MIN_CLIP_SECONDS = 15.0
MAX_CLIP_SECONDS = 150.0
FADE_IN_SECONDS = 0.15
FADE_OUT_SECONDS = 0.30
COPY_ATTEMPTS = 3
CLIP_HASHTAGS = 4

COPY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "hook", "tags"],
    "additionalProperties": False,
}


_STOP = frozenset("a an and as at by for from in into is of on or over the to up with after amid".split())
SAME_TITLE_OVERLAP = 0.6   # at or above this share of the shorter title's words in common, two titles compete with each other


def _title_words(title):
    return {w for w in re.findall(r"[a-z0-9]+", str(title or "").lower().replace("\u2011", "")) if w not in _STOP}


def too_like(title, others):
    """The first of `others` that `title` repeats or nearly repeats (most of the shorter one's words in common), else None."""
    mine = _title_words(title)
    for other in others or ():
        theirs = _title_words(other)
        if mine and theirs and len(mine & theirs) / min(len(mine), len(theirs)) >= SAME_TITLE_OVERLAP:
            return other
    return None


def build_copy_prompt(show_name):
    return (
        f'You write the YouTube title, description and tags for one short video from "{show_name}", a daily audio newscast. '
        "The video is the audio of ONE news story from today's episode. You are given that story's spoken text and its name; "
        "write only about that story, using only what the text says.\n\n"
        "- title: at most 70 characters (a hard limit, so count them; aim for 55-65). Open with the real name of the company, "
        "district, agency or place, then what happened, in plain present tense (e.g. \"Waterbury Schools Confirm Ransomware "
        "Attempt Hits 1,500 Accounts\"). It must state the new development, not just name the subject. No acronym a general "
        "reader would not recognise, never clickbait, never the show name first.\n"
        "- If you are given titles to stay clear of, yours must not repeat or paraphrase any of them: lead with a different "
        "word and bring out a different angle of the same story (who is asking for what, a number, a place, a consequence), "
        "so the two never compete for the same search.\n"
        "- hook: one or two plain sentences. The FIRST is short - aim for about 100 characters, never more than 125 - and opens "
        "with the real name and the new development, dense with the names a viewer would search for. No links, hashtags or "
        "timestamps.\n"
        "- tags: 5-10 tags, no '#': organizations, companies, products, places and topics from the story. NEVER a person's "
        "name. No duplicates.\n\n"
        f"{K12_PROMPT_RULE} (tags are the exception: write K-12 there with an ordinary hyphen.)"
    )


def clip_copy_problems(copy, avoid_titles=()):
    """{field: [sentence, ...]} for a clip's copy that breaks a rule ({} when it is fine): the full-episode rules for the title
    and first sentence (youtube_copy), plus 5-10 distinct tags that are not hashtags."""
    tags = [str(t).strip() for t in copy.get("tags") or [] if str(t).strip()]
    problems = youtube_copy_problems(
        {"youtube_title": copy.get("title", ""), "youtube_description": copy.get("hook", ""), "youtube_tags": []}
    )
    rival = too_like(copy.get("title", ""), avoid_titles)
    if rival:
        problems.setdefault("youtube_title", []).append(
            f"is too close to the existing title \"{rival}\"; use a different lead word and a different angle on the story"
        )
    if not 5 <= len(tags) <= 10:
        problems.setdefault("tags", []).append(f"has {len(tags)} tags; it must have 5 to 10")
    if len({t.lower() for t in tags}) != len(tags):
        problems.setdefault("tags", []).append("repeats a tag")
    if any(t.startswith("#") for t in tags):
        problems.setdefault("tags", []).append("has a tag starting with #")
    return problems


def generate_clip_copy(anthropic_generate, show_name, story_name, story_text, avoid_titles=()):
    """{title, hook, tags} for one story. Raises RuntimeError if no attempt keeps to the rules."""
    system = build_copy_prompt(show_name)
    avoid_titles = [t for t in avoid_titles or () if t]
    feedback = ""
    last = {}
    for _ in range(COPY_ATTEMPTS):
        text = anthropic_generate(
            system=system,
            user_content=(
                f"Story name: {story_name}\n\nSpoken text of the story:\n\n{story_text}"
                + ("\n\nTitles to stay clear of:\n" + "\n".join(f"- {t}" for t in avoid_titles) if avoid_titles else "")
                + feedback
            ),
            tools=[],
            response_schema=COPY_SCHEMA,
        )
        copy = json.loads(text)
        problems = clip_copy_problems(copy, avoid_titles)
        if not problems:
            return copy
        last = copy
        names = {"youtube_title": "title", "youtube_description": "hook"}
        lines = [f"{names.get(field, field)} {sentence}" for field, sentences in problems.items() for sentence in sentences]
        feedback = "\n\nYOUR PREVIOUS ATTEMPT BROKE A RULE:\n- " + "\n- ".join(lines) + "\nRewrite title, hook and tags, fixing these."
    raise RuntimeError(f"No attempt at the clip copy kept to the rules (last title: {last.get('title')!r}).")


def clip_description(hook, full_episode_url, website_url, boilerplate, hashtags):
    """The hook, the link to the full episode (the point of a clip), the website page, the show's footer, then hashtags last."""
    parts = [hook.strip()]
    if full_episode_url:
        parts.append(f"This is one story from today's edtech newscast. Watch the full newscast: {full_episode_url}")
    if (website_url or "").strip():
        parts.append(f"Full show notes and transcript: {website_url.strip()}")
    if (boilerplate or "").strip():
        parts.append(boilerplate.strip())
    tags = hashtag_line(list(hashtags or [])[:CLIP_HASHTAGS])
    if tags:
        parts.append(tags)
    return "\n\n".join(parts)


def plan_clips(chapters, paragraphs):
    """
    The clips to make: [{"story": n, "name", "start", "end", "text"}] for each news story (chapter 1 onward; chapter 0 is the
    opening). A story that is too short or too long for a clip is left out. `paragraphs` are the script's news paragraphs, the
    opening first.
    """
    plan = []
    for number, chapter in enumerate(chapters[1:], start=1):
        start, name, end = float(chapter[0]), str(chapter[1]), float(chapter[2])
        if number >= len(paragraphs):
            break
        if not (MIN_CLIP_SECONDS <= end - start <= MAX_CLIP_SECONDS):
            logger.info("Story %d (%s) is %.0f seconds long; no clip.", number, name, end - start)
            continue
        plan.append({"story": number, "name": name, "start": start, "end": end, "text": paragraphs[number]})
    return plan[:MAX_CLIPS_PER_EPISODE]


def cut_audio(source_path, start, end, ffmpeg_bin, run=subprocess.run):
    """MP3 bytes of source_path from start to end, with a short fade at each end so the cut never clicks."""
    length = end - start
    fade = f"afade=t=in:d={FADE_IN_SECONDS},afade=t=out:st={max(0.0, length - FADE_OUT_SECONDS):.3f}:d={FADE_OUT_SECONDS}"
    result = run(
        [ffmpeg_bin, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", source_path, "-af", fade,
         "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3", "pipe:1"],
        capture_output=True,
    )
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError("ffmpeg could not cut the story's audio.")
    return result.stdout


def stored_clips(meta):
    """[{"story", "video_id"}] already made for this episode."""
    try:
        data = json.loads(meta.get("ng_youtube_clips") or "[]")
    except (TypeError, ValueError):
        return []
    return [c for c in data if isinstance(c, dict) and c.get("video_id")]


# --- the queue: which episode still needs its clips -----------------------------------------------------------------------
# The full episode's upload leaves a note here (no network, no delay), and a later phase of the pass makes one clip per pass.
# A small file keeps an idle minute free: with nothing queued the phase does no work and asks the site for nothing.

import os
import time
from pathlib import Path

QUEUE_PATH = Path(__file__).resolve().parent / ".state" / "clips-pending.json"
AUDIO_DIR = Path(__file__).resolve().parent / ".state" / "clips"
QUEUE_MAX_AGE_SECONDS = 8 * 3600     # clips that are not made within this long are no longer worth making
MAX_FAILURES = 3


def _read(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data))
    os.replace(temporary, path)


def queue_episode(show_id, episode_id, video_id, path=None, now=None):
    data = _read(path or QUEUE_PATH)
    data[str(show_id)] = {"episode_id": int(episode_id), "video_id": str(video_id), "queued_at": now if now is not None else time.time(), "failures": 0}
    _write(path or QUEUE_PATH, data)


def queued_for(show_id, path=None, now=None):
    """The queued entry for a show, or None (nothing queued, or the entry is too old to be worth acting on)."""
    entry = _read(path or QUEUE_PATH).get(str(show_id))
    if not isinstance(entry, dict) or not entry.get("episode_id"):
        return None
    if (now if now is not None else time.time()) - float(entry.get("queued_at") or 0) > QUEUE_MAX_AGE_SECONDS:
        return None
    return entry


def drop(show_id, path=None):
    data = _read(path or QUEUE_PATH)
    if data.pop(str(show_id), None) is not None:
        _write(path or QUEUE_PATH, data)


def clear_failures(show_id, path=None):
    """A clip was made, so earlier failed passes no longer count against the episode."""
    data = _read(path or QUEUE_PATH)
    entry = data.get(str(show_id))
    if isinstance(entry, dict) and entry.get("failures"):
        entry["failures"] = 0
        _write(path or QUEUE_PATH, data)


def note_failure(show_id, path=None):
    """Counts a failed pass for the show's queued episode; returns the new count (the entry is dropped at MAX_FAILURES)."""
    data = _read(path or QUEUE_PATH)
    entry = data.get(str(show_id))
    if not isinstance(entry, dict):
        return 0
    entry["failures"] = int(entry.get("failures", 0)) + 1
    if entry["failures"] >= MAX_FAILURES:
        data.pop(str(show_id), None)
    _write(path or QUEUE_PATH, data)
    return entry["failures"]
