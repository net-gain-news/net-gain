"""
Cron entry point (SPEC.md Section 3.1): invoked directly as a CLI process by
a single Canspace cron entry, frequently. Each pass checks every Active show
for anything due. Phase 3 added script generation; Phase 4 added detecting
an elapsed finalization countdown (Section 8.1); Phase 5 added metadata
generation and Captivate publishing (Section 6.1); Phase 6 added website
publishing (Section 6.2); Phase 8 added image rendering (Section 7); Phase 9
adds YouTube publishing (Section 6.3). Metadata generation and all three
publish targets are deliberately triggered at the same moment - the closest
point to actual publication, per the Phase 4 amendment deferring generation
work to avoid wasting it on episodes later aborted and replaced. Later
phases extend the same loop further, per CLAUDE.md's architecture note that
manual and scheduled triggers must share one code path.

Each show is processed in complete isolation (Section 3.1: "each show's
processing must run as a fully independent, isolated process with no shared
lock or queue across shows") - one show's failure is logged and alerted on,
never allowed to stop the loop for the rest. Within one show, Captivate,
website, and YouTube publishing are likewise isolated from each other and
from script generation (Section 9: publish-target independence) - a failure
in one must never prevent attempts at the other two. YouTube is the one
exception to every other step's single-tick-pass completion: a real
processing delay on YouTube's side (sometimes several minutes) means its
publish step spans two tick passes - see youtube_publish_due()'s "upload" vs
"verify" modes.
"""

import html
import json
import logging
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import requests

import audio_alignment
import youtube_clips
import edtech_index
import kit_email
import facebook_post
import facebook_token
import linkedin_art
import linkedin_copy
import linkedin_post
import linkedin_token
import newscast_updates
import page_content
import photo_library
import script_hold
import site_cache
import youtube_client as yt
from anthropic_client import generate as anthropic_generate
from audio_conversion import convert_to_captivate_bitrate
import alert_memory
from audio_replacement import captivate_episode_id, process_audio_replacements
from captivate_client import (
    CAPTIVATE_ACCOUNT_TIMEZONE, CaptivateClient, extract_episodes, find_existing_episode, secure_show_ad_slots,
    set_episode_link, slot_problems, unwrap_episode, v2_post_roll_count,
)
from config import ConfigError, load_config
from kit_client import KitClient, KitError
from facebook_client import FacebookClient, FacebookError
from linkedin_client import LinkedInClient, LinkedInError
from image_generation import render_plain_for_episode, IMAGE_META_KEYS, build_vertex_client, render_images_for_episode
from entities import ensure_entities, news_paragraphs as entities_news_paragraphs
from metadata_generation import generate_metadata_for_episode
from notify import notify_failure, send_notice
from run_lock import (FetchBusy, ShowBusy, clear_fetch_failure, fetch_backoff_remaining, fetch_lock, note_fetch_failed,
                      show_lock)
from script_generation import generate_script_for_show
from text_rules import set_retired_tickers
from signature_strip import refresh_signature_strip
from video_composition import ffmpeg_path, render_still_video
from wp_client import WPClient
from youtube_checklist import evaluate as evaluate_youtube_checklist
from youtube_copy import MAX_HASHTAGS as YOUTUBE_MAX_HASHTAGS, assemble_description

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("net_gain.tick")

WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# Deliberately not per-show-configured and set well below any plausible real
# script (a spoken daily newscast segment, even a short one, runs well past
# this) rather than tuned to any one show's target length - a general floor
# that a garbage non-script response (an apology, a truncation) would fail,
# not a substitute for the human review script_reviewed already provides.
# Raised from 150 (2026-09-10): a live failure - Claude narrating an extended
# web_search server-tool-limit troubleshooting attempt before giving up - was
# verbose enough to clear 150 words and was wrongly marked done, not degraded.
# 250 is still far below an actual newscast script's length, so this remains
# a floor against non-scripts, not a proxy for real editorial quality.
MIN_SCRIPT_WORDS = 250


# YouTube's own processing delay (SPEC Section 6.3: "sometimes several
# minutes") means youtube_published needs two genuinely different timeouts,
# unlike any other step: how long to wait before treating an upload that
# never recorded a video id as dead (STALL), and how long to wait before
# giving up on a video stuck in YouTube's own processing queue (TIMEOUT).
# Both are this build's own judgment call, not SPEC-pinned values.
YOUTUBE_UPLOAD_STALL_MINUTES = 45
YOUTUBE_PROCESSING_TIMEOUT_MINUTES = 120

# YouTube publish is deliberately sequenced after Captivate and website
# (2026-09-30, explicit operator request): both platforms must already be
# done before YouTube becomes eligible, with a buffer afterward - not just
# for the runway it gives to catch and fix a bad audio file before YouTube
# commits to anything, but because it's what makes a real link to the
# episode's website page safe to include in the YouTube description at all.
# Metadata (and therefore ng_meta_youtube_description) can be generated by
# whichever of Captivate/website/YouTube needs it first, often before the
# website has actually published and gotten a real ng_url_website - so the
# website link is never baked into that stored text; it's assembled fresh
# at actual upload time instead (see build_final_youtube_description()),
# using a URL this gate guarantees already exists by then.
YOUTUBE_PUBLISH_DELAY_MINUTES = 5

# Net_Gain_Step_Status::apply_update() stores each step's 'at' timestamp via
# current_time('mysql') - in the WP site's own timezone (Settings > General),
# NOT GMT, unlike ng_finalization's own timestamps (which deliberately use
# current_time('mysql', true) to avoid exactly this ambiguity). The zone's name comes from the plugin with
# every show ('site_timezone'), so it follows that setting rather than a
# copy of it kept here; only the youtube_publish_due() delay comparison needs it.

def _gmt_mysql(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def show_zone(show, key):
    """
    The ZoneInfo for one of a show's zone settings ('script_timezone', 'publish_timezone', 'site_timezone'), all sent by
    the plugin as named zones (never fixed UTC offsets, so daylight/standard shifts follow automatically). An unknown
    name raises rather than quietly falling back, so a bad setting fails loudly instead of firing at the wrong hour.
    """
    return ZoneInfo(show.get(key) or "UTC")


def script_generation_due(show, today_str, now_local):
    pending = [
        action
        for action in show.get("pending_actions", []) or []
        if action.get("action") == "generate_script" and action.get("status") == "pending"
    ]
    if pending:
        return pending[0].get("episode_date") or today_str, pending

    recording_days = show.get("recording_days") or []
    target_time = show.get("target_time") or ""
    if WEEKDAY_KEYS[now_local.weekday()] in recording_days and target_time:
        if now_local.strftime("%H:%M") >= target_time:
            return today_str, []

    return None, []


def _parse_site_local_at(at_string, site_zone):
    """
    Parses a Net_Gain_Step_Status 'at' value - site-local (the show's
    'site_timezone', sent by the plugin), unlike ng_finalization's GMT timestamps - into a UTC-aware
    datetime. Returns None if absent, rather than raising, since a step
    that's genuinely still pending has no 'at' yet.
    """
    if not at_string:
        return None
    naive = datetime.fromisoformat(at_string)
    return naive.replace(tzinfo=site_zone).astimezone(timezone.utc)


def check_finalizations(wp, show):
    """
    An upload finalizes the episode itself (the plugin's audio route), so there is nothing to wait out. This only
    settles an episode recorded while the 90-second upload countdown still existed and was uploaded just before that
    was removed: it would otherwise sit in "counting_down" forever. Returns True if it settled any.
    """
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        finalization = episode.get("finalization") or {}
        if finalization.get("state") != "counting_down":
            continue
        finalization["state"] = "finalized"
        finalization["finalized_at"] = _gmt_mysql(datetime.now(timezone.utc))
        wp.update_episode_meta(episode["id"], {"ng_finalization": finalization})
        logger.info("Episode %s (%s) was still in the retired upload countdown - marked finalized.", episode["id"], show["name"])
        acted = True
    return acted


def compute_target_publish_moment(show, finalization):
    """
    The earliest moment (UTC) an episode is allowed to publish. Immediate
    mode: as soon as finalized. Scheduled mode: the next occurrence of
    publish_time (in publish_timezone) at or after the moment it was
    finalized (Section 8.2's "records Pacific afternoon, publishes 7am
    Eastern the next day" example - always the next upcoming occurrence,
    never one that's already passed).
    """
    finalized_raw = finalization.get("finalized_at")
    finalized_at = (
        datetime.fromisoformat(finalized_raw).replace(tzinfo=timezone.utc)
        if finalized_raw
        else datetime.now(timezone.utc)
    )

    if (show.get("publish_mode") or "immediate") != "scheduled":
        return finalized_at

    publish_tz = show_zone(show, "publish_timezone")
    hour, minute = (int(part) for part in (show.get("publish_time") or "00:00").split(":"))

    finalized_local = finalized_at.astimezone(publish_tz)
    target_local = finalized_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target_local <= finalized_local:
        target_local += timedelta(days=1)

    return target_local.astimezone(timezone.utc)


def images_due(show, episode):
    """
    Unlike metadata_generated/Captivate/website publishing, images have no
    publish-timing gate - Section 8.3's amendment requires image generation
    to remain triggerable as soon as audio is received, not deferred to
    publish time. Returns (due, pending_actions).
    """
    step_status = episode.get("step_status") or {}
    if step_status.get("audio_received", {}).get("status", "pending") not in ("done", "degraded"):
        return False, []

    current = step_status.get("images_rendered", {}).get("status", "pending")
    pending = [
        a for a in show.get("pending_actions", []) or []
        if a.get("action") == "generate_images" and a.get("status") == "pending"
        and a.get("episode_date") in (None, "", episode.get("episode_date"))
    ]
    if current in ("done", "degraded") and not any(a.get("force") for a in pending):
        return False, pending
    return True, pending


def render_episode_images(wp, client, vertex_client, config, show, episode, pending):
    """Renders one episode's images (or draws a plain one and says so); never raises."""
    episode_id = episode["id"]
    try:
        wp.update_step(episode_id, "images_rendered", "in_progress")
        # The newest request says what is wanted: one size or all, a chosen photo, or a different one.
        asked = pending[-1] if pending else {}
        result = render_images_for_episode(
            wp, vertex_client, lambda **kwargs: anthropic_generate(client, **kwargs), show, episode_id,
            spec=asked.get("spec") or "", photo_id=int(asked.get("photo_id") or 0), fresh=bool(asked.get("fresh")),
        )
        wp.update_step(episode_id, "images_rendered", "done")
        if isinstance(result, dict) and result.get("relaxed"):
            warn_photo_library_low(wp, config, show, episode.get("episode_date", ""))
        for action in pending:
            wp.update_action(show["id"], action["id"], "done")
        logger.info("Rendered images for episode %s (%s).", episode_id, show["name"])
    except Exception as exc:
        logger.exception("Image rendering failed for episode %s (%s)", episode_id, show["name"])
        try:
            drawn = render_plain_for_episode(wp, show, episode_id)
        except Exception as plain_exc:
            logger.exception("The plain picture could not be drawn either for episode %s (%s)", episode_id, show["name"])
            wp.update_step(episode_id, "images_rendered", "failed", note=str(exc)[:500])
            for action in pending:
                wp.update_action(show["id"], action["id"], "failed")
            notify_failure(config, show["name"], "images_rendered", f"{exc} (and no plain picture: {plain_exc})")
            return
        wp.update_step(episode_id, "images_rendered", "degraded", note=str(exc)[:500])
        for action in pending:
            wp.update_action(show["id"], action["id"], "done")
        what = "used a plain picture" if drawn else "kept the earlier picture"
        notify_failure(config, show["name"], f"images_rendered ({what})", str(exc))


def process_image_rendering(wp, client, vertex_client, config, show):
    """Returns True if any episode was worked on."""
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        due, pending = images_due(show, episode)
        if not due:
            continue
        acted = True
        render_episode_images(wp, client, vertex_client, config, show, episode, pending)
    return acted


# A Captivate publish that fails is tried again by itself, a few times and no more. A retry never creates a second episode:
# publish_to_captivate() picks up the one an earlier attempt created.
MAX_CAPTIVATE_ATTEMPTS = 3
CAPTIVATE_RETRY_MINUTES = 2


def _captivate_failure_key(episode_id, number):
    return f"captivate-failure:{episode_id}:{number}"


def captivate_failures(episode_id, memory=None):
    memory = memory or alert_memory
    return sum(1 for n in range(1, MAX_CAPTIVATE_ATTEMPTS + 1) if memory.already_sent(_captivate_failure_key(episode_id, n)))


def record_captivate_failure(episode_id, memory=None):
    """Counts one more failed attempt and returns the new count. Never raises."""
    memory = memory or alert_memory
    number = min(captivate_failures(episode_id, memory) + 1, MAX_CAPTIVATE_ATTEMPTS)
    try:
        memory.mark_sent(_captivate_failure_key(episode_id, number))
    except OSError:
        logger.exception("Could not remember that a Captivate attempt failed for episode %s.", episode_id)
    return number


def captivate_publish_due(show, episode, memory=None, now=None):
    now = now or datetime.now(timezone.utc)
    finalization = episode.get("finalization") or {}
    if finalization.get("state") != "finalized":
        return False

    step_status = episode.get("step_status") or {}

    # Explicit human-operator requirement (2026-09-12): never publish before
    # images are ready. This mirrors a prerequisite WordPress already enforces
    # server-side (captivate_published requires images_rendered) - but without
    # checking it here too, a premature attempt would hit a confusing double
    # failure (the attempt itself rejected, then the except block's own try to
    # record "failed" rejected too, since that transition is equally blocked -
    # leaving the step silently stuck at "pending" with no alert ever firing).
    # metadata_generated isn't checked here because it's generated just-in-time
    # a few lines below, in the same pass, when needed - only images_rendered
    # has no such synchronous trigger from this code path.
    if step_status.get("images_rendered", {}).get("status", "pending") not in ("done", "degraded"):
        return False

    current = step_status.get("captivate_published", {}).get("status", "pending")
    pending = [
        a
        for a in show.get("pending_actions", []) or []
        if a.get("action") == "publish_captivate" and a.get("status") == "pending"
    ]
    if current in ("done", "degraded") and not any(a.get("force") for a in pending):
        return False

    if current == "failed" and not pending:    # an automatic retry; a "run it again" request is always honoured
        if captivate_failures(episode["id"], memory) >= MAX_CAPTIVATE_ATTEMPTS:
            return False
        failed_at = _parse_site_local_at(step_status["captivate_published"].get("at"), show_zone(show, "site_timezone"))
        if failed_at and now < failed_at + timedelta(minutes=CAPTIVATE_RETRY_MINUTES):
            return False

    return now >= compute_target_publish_moment(show, finalization)


RECENT_HEADLINES_LIMIT = 14


def recent_headlines(wp, show_id, episode_date, limit=RECENT_HEADLINES_LIMIT):
    """
    The show's most recent published headlines before this episode (newest first), shown to the model as context
    so it can recognise follow-up stories - "new reporting on a breach reported last month" must not be headlined
    as if the breach were new. Best effort: any failure just means no context.
    """
    try:
        episodes = wp.list_episodes_for_show(show_id)
    except Exception:
        logger.warning("Could not read recent headlines for show %s; generating without them.", show_id, exc_info=True)
        return []
    rows = []
    for episode in episodes or []:
        meta = episode.get("meta", {}) or {}
        day = meta.get("ng_episode_date") or ""
        title = meta.get("ng_meta_aioseo_title") or (episode.get("title") or {}).get("rendered", "")
        if day and day < (episode_date or "9999") and title:
            rows.append((day, html.unescape(title)))
    rows.sort(reverse=True)
    return [title for _day, title in rows[:limit]]


# Stored fields an editor has taken over: when ng_seo_hand_edited is set (the plugin sets it when the SEO title or
# description is written by hand in AIOSEO), regeneration leaves these alone (2026-10-21, Arbor episode).
HAND_EDITED_FIELDS = ("ng_meta_aioseo_title", "ng_meta_aioseo_description", "ng_meta_website_excerpt")


def hand_edited_fields(meta):
    return HAND_EDITED_FIELDS if (meta or {}).get("ng_seo_hand_edited") else ()


def generate_metadata(wp, client, show, episode_id, force=False, config=None):
    """
    Generates and stores the episode's metadata (titles, notes, descriptions...). Idempotent: the Captivate, website
    and YouTube paths each call this, and each decides from a status snapshot that can be stale within one tick -
    on 2026-10-19 the Captivate path and the website path both generated, so Captivate and the website published
    different titles for the same episode. So the stored record is checked first and a finished set is never
    regenerated unless force is set (an explicit operator re-run).
    """
    episode = wp.get_episode(episode_id)
    meta = episode.get("meta", {})

    status = ((meta.get("ng_step_status") or {}).get("metadata_generated") or {}).get("status")
    if not force and status in ("done", "degraded") and meta.get("ng_meta_captivate_title") and meta.get("ng_meta_aioseo_title"):
        logger.info("Metadata for episode %s is already generated; not regenerating.", episode_id)
        ensure_entities(wp, lambda **kwargs: anthropic_generate(client, **kwargs), show, episode_id)
        ensure_page_content(wp, client, show, episode_id, meta, config=config)
        return

    metadata = generate_metadata_for_episode(
        lambda **kwargs: anthropic_generate(client, **kwargs),
        show["name"],
        meta.get("ng_episode_date", ""),
        meta.get("ng_script_final", ""),
        recent_titles=recent_headlines(wp, show.get("id"), meta.get("ng_episode_date", "")),
    )

    # ng_meta_youtube_description stores only the AI-written story content -
    # the website link and the show's fixed footer are deliberately NOT
    # baked in here (see build_final_youtube_description()). Metadata can be
    # generated by whichever publish path needs it first, which is often
    # before the website has actually published and gotten a real URL, so
    # assembling the final description has to wait until actual upload time
    # instead, when a real link is guaranteed to exist.
    fields = {
        "ng_meta_captivate_title": metadata["captivate_title"],
        "ng_meta_captivate_notes": metadata["captivate_notes"],
        "ng_meta_aioseo_title": metadata["aioseo_title"],
        "ng_meta_aioseo_description": metadata["aioseo_description"],
        "ng_meta_website_excerpt": metadata["website_excerpt"],
        "ng_meta_youtube_title": metadata["youtube_title"],
        "ng_meta_youtube_description": metadata["youtube_description"],
        "ng_meta_youtube_tags": metadata["youtube_tags"],
    }
    for key in hand_edited_fields(meta):
        fields.pop(key, None)
    # A field an editor has changed on the Newscast screen is also refused by the site itself.
    wp.update_episode_meta(episode_id, fields)
    wp.update_step(episode_id, "metadata_generated", "done")
    if metadata.get("fallback_reason"):
        notify_failure(
            config or {}, show["name"], "headline (published a plain one from the script)",
            f"The newscast of {meta.get('ng_episode_date', '')} went out with plain titles and summaries taken straight from "
            f"the script. Rewrite them on the Newscast screen. {metadata['fallback_reason']}",
        )
    ensure_page_content(wp, client, show, episode_id, meta, force=force, config=config)
    # Topic tags for the website's related-newscast links and topic pages: enrichment, never blocks (entities.py).
    ensure_entities(wp, lambda **kwargs: anthropic_generate(client, **kwargs), show, episode_id)


def ensure_page_content(wp, client, show, episode_id, meta, force=False, config=None):
    """
    Stores the page's words as fields (page_content.py), once. Never raises: without them the website falls back to matching
    the script against its link captions, and the operator is told.
    """
    if meta.get("ng_page_content") and not force:
        return
    try:
        content = page_content.build_page_content(
            lambda **kwargs: anthropic_generate(client, **kwargs), meta.get("ng_script_final", ""))
        if content is None:
            raise RuntimeError("no usable layout for this script")
        wp.update_episode_meta(episode_id, {"ng_page_content": json.dumps(content, ensure_ascii=False)})
    except Exception as exc:
        logger.warning("Could not lay out the page for episode %s: %s", episode_id, exc, exc_info=True)
        notify_failure(config or {}, show["name"], "page layout",
                       f"The newscast of {meta.get('ng_episode_date', '')} could not be split into stories for its page "
                       f"({exc}). Check the page and edit it on the Newscast screen.")


def append_notes_footer(notes, footer):
    """
    Put the show's fixed footer (HTML, e.g. the sponsor line) at the end of a Captivate show-notes body, on its own line.
    Idempotent - a body that already ends with it is returned unchanged - and a blank footer changes nothing.
    """
    notes = notes or ""
    footer = (footer or "").strip()
    if not footer or footer in notes:
        return notes
    return notes.rstrip() + ("\n" if notes.strip() else "") + footer


# How far ahead of its creation an episode is dated, so its ad slot is saved before listeners can reach it. The slot
# step normally takes seconds and gives up after about 30 seconds of waiting (captivate_client.SLOT_ATTEMPT_WAITS).
CAPTIVATE_LEAD_SECONDS = 60
# How long past the publish time to keep waiting for Captivate to show the episode as Published.
LIVE_WAIT_AFTER_RELEASE_SECONDS = 240
LIVE_POLL_SECONDS = 10


def compute_captivate_release_moment(show, finalization, now=None):
    """When the new Captivate episode goes live: its target publish moment, but never sooner than the lead from now."""
    now = now or datetime.now(timezone.utc)
    return max(compute_target_publish_moment(show, finalization), now + timedelta(seconds=CAPTIVATE_LEAD_SECONDS))


def _captivate_date(moment):
    return moment.astimezone(CAPTIVATE_ACCOUNT_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def compute_captivate_date_field(show, finalization, now=None):
    """
    Isolated from publish_to_captivate() purely so this can be unit-tested
    without a live wp/captivate client - the timezone bug this fixes (2026-
    09-12) was subtle enough in its symptom (a several-hour-future
    misinterpretation, not an outright error) to warrant a real regression
    test, not just a code comment.
    """
    return _captivate_date(compute_captivate_release_moment(show, finalization, now))


def secure_ad_slots(captivate, config, show, cap_id):
    """Adds the episode's ad slot before it goes live. A failure is alerted at once and never holds the episode back. Never raises."""
    problems = secure_show_ad_slots(captivate, show["captivate_show_id"], cap_id)
    if problems:
        notify_failure(
            config or {}, show["name"], "captivate_ad_slots",
            f"Captivate episode {cap_id} does not have the right ad slot: {'; '.join(problems)}. The pipeline is publishing it "
            "anyway so the news is not held up. Unless this is fixed it will play without campaign ads. The slots are checked "
            "again once it is live.",
        )
    return not problems


def wait_until_live(captivate, cap_id, release, sleep=None, clock=None):
    """Waits for Captivate to show the episode as Published and returns it; raises if it has not by a few minutes past `release`."""
    sleep = sleep or time.sleep
    clock = clock or (lambda: datetime.now(timezone.utc))
    deadline = release + timedelta(seconds=LIVE_WAIT_AFTER_RELEASE_SECONDS)
    while True:
        status = None
        try:
            record = unwrap_episode(captivate.get_episode(cap_id))
            status = record.get("status")
            if status == "Published":
                return record
        except Exception:
            logger.warning("Could not read Captivate episode %s while waiting for it to go live.", cap_id, exc_info=True)
        if clock() >= deadline:
            raise RuntimeError(
                f"Captivate still shows episode {cap_id} as {status or 'unreadable'} "
                f"{LIVE_WAIT_AFTER_RELEASE_SECONDS // 60} minutes after it should have gone live."
            )
        sleep(LIVE_POLL_SECONDS)


def create_captivate_episode(wp, captivate, show, episode_id, meta, title, finalization):
    """Uploads the audio, creates the episode dated a little ahead, and saves its address at once. Returns (id, number, release)."""
    captivate_show_id = show["captivate_show_id"]
    audio_id = meta.get("ng_audio_attachment_id")
    if not audio_id:
        raise RuntimeError("No audio attached to this episode yet.")
    audio_url = wp.get_attachment_url(audio_id)
    audio_bytes = wp.download_binary(audio_url)
    # Real-world requirement (2026-09-21): Captivate needs 192kbps CBR; the
    # show's production software outputs 320kbps CBR. Converts a working copy
    # for this upload only - the original file in WP's media library (used
    # for website playback and YouTube's video audio track) stays untouched
    # at its original bitrate, since neither of those needs this constraint.
    # No dashboard step of its own (explicit instruction) - a conversion
    # failure surfaces as a normal captivate_published "failed" status via
    # the same try/except this whole function already runs inside.
    audio_bytes = convert_to_captivate_bitrate(audio_bytes)
    # Output is always MP3 regardless of the source extension, now that it's
    # been transcoded - force the uploaded filename to match, rather than
    # uploading MP3 bytes under a possibly-mismatched source extension.
    filename = Path(audio_url.rsplit("/", 1)[-1] or "episode.mp3").stem + ".mp3"
    media_id = captivate.upload_media(captivate_show_id, audio_bytes, filename)

    episode_number = captivate.get_next_episode_number(captivate_show_id)
    release = compute_captivate_release_moment(show, finalization)    # worked out after the upload, so the lead is not spent on it
    date_field = _captivate_date(release)
    payload = {
        "shows_id": captivate_show_id,
        "title": title,
        "shownotes": append_notes_footer(meta.get("ng_meta_captivate_notes", ""), show.get("captivate_notes_footer")),
        "media_id": media_id,
        "date": date_field,
        "status": "Published",    # with a date still ahead, Captivate holds it as Scheduled until then
        "episode_number": episode_number,
    }
    image_id = meta.get("ng_image_square_id")
    if image_id:
        payload["episode_art"] = wp.get_attachment_url(image_id, original=True)    # the 3000 px file, not WordPress's 2560 px "-scaled" copy

    created = captivate.create_episode(payload)
    new_episode_id = created.get("id") or (created.get("episode") or {}).get("id")
    if not new_episode_id:
        raise RuntimeError(f"Captivate did not return an episode id from creation: {created}")
    _save_captivate_address(wp, episode_id, new_episode_id)    # first, so that nothing that fails later can lead to a second episode
    logger.info("Captivate episode %s created (sent date=%s as %s).", new_episode_id, date_field, CAPTIVATE_ACCOUNT_TIMEZONE.key)
    return new_episode_id, episode_number, release


def _save_captivate_address(wp, episode_id, cap_id):
    # Captivate's episode object (confirmed directly via GET /shows/{id}/episodes,
    # 2026-09-19) has no "link"/"url" field at all. The public embed URL has to be
    # built from the episode's own id instead, same pattern the website theme's
    # show-level /latest/ fallback already uses successfully:
    # https://player.captivate.fm/episode/{EPISODE_ID}.
    wp.update_episode_meta(episode_id, {"ng_url_captivate": f"https://player.captivate.fm/episode/{cap_id}"})


def publish_to_captivate(wp, captivate, show, episode_id, finalization, config=None):
    """
    Puts one episode live on Captivate with its ad slot and returns its episode number. Safe to run again after any
    failure: an episode an earlier attempt created is picked up and finished, never created a second time.
    """
    captivate_show_id = show.get("captivate_show_id")
    if not captivate_show_id:
        raise RuntimeError(f"Show '{show['name']}' has no Captivate show connected yet.")

    captivate.ensure_authenticated()
    captivate.verify_account_timezone(captivate_show_id)    # before anything is created; see captivate_client.CAPTIVATE_ACCOUNT_TIMEZONE

    episode = wp.get_episode(episode_id)
    meta = episode.get("meta", {})
    title = meta.get("ng_meta_captivate_title") or episode.get("title", {}).get("rendered", "")

    cap_id = captivate_episode_id(meta)
    if not cap_id:
        cap_id = find_existing_episode(extract_episodes(captivate.list_episodes(captivate_show_id)), title, datetime.now(timezone.utc))
        if cap_id:
            _save_captivate_address(wp, episode_id, cap_id)
    created_now = not cap_id
    if created_now:
        cap_id, episode_number, release = create_captivate_episode(wp, captivate, show, episode_id, meta, title, finalization)
    else:
        logger.info("Episode %s is already on Captivate as %s; finishing that one.", episode_id, cap_id)
        release = datetime.now(timezone.utc) + timedelta(seconds=CAPTIVATE_LEAD_SECONDS)

    # The ad slot comes first: it has to be saved before the publish time, and nothing below may delay it.
    secure_ad_slots(captivate, config, show, cap_id)

    # Full end-to-end verification (Section 6.1 & 9): re-fetch and confirm, rather
    # than trusting the create call's own success response alone.
    record = unwrap_episode(captivate.get_episode(cap_id))
    if created_now and record.get("title") != title:
        raise RuntimeError(
            f"Verification failed: re-fetched Captivate episode title {record.get('title')!r} "
            f"does not match what was sent {title!r}."
        )

    record = wait_until_live(captivate, cap_id, release)
    logger.info("Captivate episode %s is live (published_date=%s).", cap_id, record.get("published_date"))
    record_audio_seconds(wp, captivate, episode_id, cap_id)
    return episode_number if created_now else record.get("episode_number")


def record_audio_seconds(wp, captivate, episode_id, captivate_episode_id, wait_seconds=0, sleep=time.sleep):
    """
    Store the episode's length as Captivate serves it (media_duration, whole seconds) in `ng_audio_seconds`. The daily
    email shows it on the Listen button and the thumbnail, so it must match the website's own player.

    Captivate finishes an episode in two steps: it first reports the length of the audio we uploaded, then, a few
    seconds later, replaces it with its processed copy (the show's post-roll added, +52 s for Net Gain Edtech) and marks
    it `amie_status: complete`. Production 2026-10-13: the length recorded right after creation (4:58) was the earlier
    one, while listeners got 5:50. So a read only counts once Captivate says complete; with `wait_seconds` it polls
    until then, and it always overwrites the stored value with the latest read. Best effort and never fatal.

    Production 2026-10-20: a late publish ran the Captivate and website steps seconds apart, and the website step read
    a complete-looking status with the upload's length (4:08) just before the swap to the processed copy (4:59).
    `amie_status` alone cannot tell the two apart; the processed copy exists once `original_media_id` is set, so a read
    counts only then. The length is truncated, not rounded, to match what Captivate and its player display (299.99 s
    reads 4:59).

    2026-11-27: an episode with dynamic ad slots gets no processed copy (the ads are inserted as each listener plays it), so
    its length is the upload's and nothing calls this with a wait. `wait_seconds` is only for a show with a stitched-in ad.
    """
    deadline = time.monotonic() + max(0, wait_seconds)
    seconds, ready = 0, False
    while True:
        try:
            episode = captivate.get_episode(captivate_episode_id)
            if isinstance(episode, dict):
                episode = episode.get("episode", episode)
            if isinstance(episode, list):
                episode = episode[0] if episode else {}
            seconds = int(float(episode.get("media_duration") or 0))
            ready = episode.get("amie_status") in (None, "complete") and ("original_media_id" not in episode or bool(episode.get("original_media_id")))
        except Exception:
            logger.warning("Could not read the length of Captivate episode %s", captivate_episode_id, exc_info=True)
            return 0
        if ready or time.monotonic() >= deadline:
            break
        sleep(10)
    if not ready and wait_seconds:
        logger.warning("Captivate episode %s was still processing after %ds; recording its provisional length of %ds.", captivate_episode_id, wait_seconds, seconds)
    if seconds > 0:
        wp.update_episode_meta(episode_id, {"ng_audio_seconds": seconds})
    return seconds


def refresh_strip_when_live(wp, show, episode_id):
    """
    Refreshes the founder's email-signature strip, but only once the episode is live on BOTH Captivate and the website:
    the strip's link opens the latest website page, and a click from an email must never land on an episode that is not
    yet playable. Called after either step succeeds, so whichever finishes second does the refresh (a Captivate retry
    after a website success included). Never raises - the signature is a nicety.
    """
    try:
        episode = wp.get_episode(episode_id)
        steps = episode.get("meta", {}).get("ng_step_status") or {}
        live = all(
            (steps.get(key) or {}).get("status") in ("done", "degraded")
            for key in ("captivate_published", "website_published")
        )
        if live:
            refresh_signature_strip(wp, show, episode_id, episode)
    except Exception:
        logger.exception("Signature strip check failed for episode %s (ignored).", episode_id)


def check_new_episode_ad_slots(wp, captivate, config, show, episode_id):
    """
    Reads back the saved ad slots once an episode is live and alerts the operator when they are not what its campaign
    needs (one dynamic post-roll with the show's default number of positions). Without this an episode just plays no
    campaign ads and every step still reads green. It cannot hear whether an ad plays. Never raises and never writes to
    Captivate. Returns True when the slots are right (or the show is not on the v2 system), False otherwise.
    """
    try:
        expected = v2_post_roll_count(captivate.get_show(show["captivate_show_id"]))
        if not expected:
            return True
        cap_id = captivate_episode_id(wp.get_episode(episode_id).get("meta", {}))
        record = unwrap_episode(captivate.get_episode(cap_id))
        slots = captivate.get_media_slots(record["media_id"])
        problems = slot_problems(slots, expected)
        if not problems:
            logger.info("Captivate episode %s has the expected ad slots (one dynamic post-roll, %s positions).", cap_id, expected)
            return True
        found = "; ".join(
            f"{s.get('type')}-roll {s.get('slot_type')} (positions {s.get('total_ad_slots')}, attached ads {len(s.get('subSlots') or [])})"
            for s in slots
        ) or "none"
        notify_failure(
            config, show["name"], "captivate_ad_slots",
            f"Captivate episode {cap_id} is live, but its saved ad slots are not what the campaign needs: " + "; ".join(problems) +
            f". Slots found: {found}. The campaign needs one dynamic post-roll with {expected} positions. Until this is fixed "
            "the campaign will not play ads on this episode.",
        )
        return False
    except Exception as exc:
        logger.exception("Could not check the ad slots of episode %s (ignored).", episode_id)
        try:
            notify_failure(config, show["name"], "captivate_ad_slots", f"The ad-slot check could not run for this episode: {exc}")
        except Exception:
            logger.exception("Could not send the ad-slot check alert.")
        return False


def publish_episode_to_captivate(wp, client, captivate, config, show, episode):
    """Generates the episode's metadata if needed and publishes it to Captivate; never raises."""
    episode_id = episode["id"]
    step_status = episode.get("step_status") or {}
    metadata_status = step_status.get("metadata_generated", {}).get("status", "pending")

    try:
        if metadata_status not in ("done", "degraded"):
            generate_metadata(wp, client, show, episode_id, config=config)

        wp.update_step(episode_id, "captivate_published", "in_progress")
        episode_number = publish_to_captivate(wp, captivate, show, episode_id, episode.get("finalization") or {}, config=config)
        wp.update_step(episode_id, "captivate_published", "done")

        for action in show.get("pending_actions", []) or []:
            if action.get("action") == "publish_captivate" and action.get("status") == "pending":
                wp.update_action(show["id"], action["id"], "done")
        logger.info(
            "Published episode %s to Captivate as episode number %s for %s.",
            episode_id, episode_number, show["name"],
        )
        check_new_episode_ad_slots(wp, captivate, config, show, episode_id)
        refresh_strip_when_live(wp, show, episode_id)
    except Exception as exc:
        logger.exception("Captivate publish failed for episode %s (%s)", episode_id, show["name"])
        wp.update_step(episode_id, "captivate_published", "failed", note=str(exc)[:500])
        for action in show.get("pending_actions", []) or []:
            if action.get("action") == "publish_captivate" and action.get("status") == "pending":
                wp.update_action(show["id"], action["id"], "failed")
        attempt = record_captivate_failure(episode_id)
        notify_failure(
            config, show["name"], "captivate_published",
            f"{exc}\n\nAttempt {attempt} of {MAX_CAPTIVATE_ATTEMPTS}. " + (
                f"The pipeline will try again by itself in {CAPTIVATE_RETRY_MINUTES} minutes."
                if attempt < MAX_CAPTIVATE_ATTEMPTS else
                "The pipeline has stopped trying. The website page, YouTube and the email are waiting for this step."
            ),
        )


# How long after an episode was handed to Captivate (or was meant to go live, for a scheduled show) it may still read anything but
# Published before the operator is told. Captivate normally flips a new episode within about a minute.
LIVE_CHECK_GRACE_MINUTES = 3


def process_captivate_live_check(wp, captivate, config, show, now=None, memory=alert_memory):
    """
    Tells the operator, once per episode, when Captivate still does not show an episode as Published a few minutes after it was
    meant to be: it is then not in the podcast feed, so Apple and the other directories cannot see it. (2026-11-03 .. 2026-11-05:
    episodes were written with a date Captivate read an hour late and sat as "Scheduled" for 59 minutes with every one of our
    steps green.) Cheap when nothing is overdue: it reads Captivate only for an episode past the grace period. Never raises and
    never changes anything on Captivate. Returns False (it never does work that needs a re-read).
    """
    now = now or datetime.now(timezone.utc)
    site_zone = show_zone(show, "site_timezone")
    overdue = []
    for episode in show.get("in_flight_episodes", []) or []:
        try:
            step = (episode.get("step_status") or {}).get("captivate_published", {})
            finalization = episode.get("finalization") or {}
            if step.get("status") not in ("done", "degraded") or finalization.get("state") != "finalized":
                continue
            due = compute_target_publish_moment(show, finalization)
            handed_over = _parse_site_local_at(step.get("at"), site_zone)
            started = max(due, handed_over) if handed_over else due
            if now >= started + timedelta(minutes=LIVE_CHECK_GRACE_MINUTES):
                overdue.append((episode, started))
        except Exception:
            logger.exception("Captivate live check could not read episode %s (ignored).", episode.get("id"))
    if not overdue:
        return False

    try:
        captivate.ensure_authenticated()
    except Exception:
        logger.exception("Captivate live check: could not sign in (ignored).")
        return False
    for episode, started in overdue:
        try:
            cap_id = captivate_episode_id(wp.get_episode(episode["id"]).get("meta", {}))
            key = f"captivate-not-live:{cap_id}"
            live_key = f"captivate-live:{cap_id}"
            if not cap_id or memory.already_sent(key) or memory.already_sent(live_key):
                continue
            record = captivate.get_episode(cap_id)
            record = record.get("episode", record) if isinstance(record, dict) else {}
            status = record.get("status")
            if status == "Published":
                try:
                    memory.mark_sent(live_key)         # confirmed; not read from Captivate again on later passes
                except OSError:
                    logger.exception("Could not remember that Captivate episode %s is live.", cap_id)
                continue
            minutes = int((now - started).total_seconds() // 60) + LIVE_CHECK_GRACE_MINUTES
            notify_failure(
                config, show["name"], "captivate_live",
                f"Captivate still shows this episode as {status or 'unknown'}, {minutes} minutes after it was handed over "
                f"(Captivate episode {cap_id}, its date reads {record.get('published_date')!r}). It is not in the podcast feed "
                "yet. Open the episode in Captivate and check its publish date.",
            )
            try:
                memory.mark_sent(key)
            except OSError:
                logger.exception("Could not remember that the live-check alert for %s was sent.", cap_id)
        except Exception:
            logger.exception("Captivate live check failed for episode %s (ignored).", episode.get("id"))
    return False


def process_captivate_publishes(wp, client, captivate, config, show):
    """Returns True if any episode was worked on."""
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        if not captivate_publish_due(show, episode):
            continue
        acted = True
        publish_episode_to_captivate(wp, client, captivate, config, show, episode)
    return acted


# An episode that is not fully out this long after it was due gets one alert, whatever the reason (a stuck step, a step
# that gave up, or an error that never reached a step). Only recent episodes are watched.
PUBLISH_STALL_MINUTES = 15
PUBLISH_WATCH_HOURS = 24


def process_publish_watchdog(config, show, now=None, memory=None):
    """Tells the operator, once per episode, that a newscast has not gone out as expected. Never raises. Returns False."""
    now = now or datetime.now(timezone.utc)
    memory = memory or alert_memory
    for episode in show.get("in_flight_episodes", []) or []:
        try:
            finalization = episode.get("finalization") or {}
            if finalization.get("state") != "finalized" or not finalization.get("finalized_at"):
                continue
            due = compute_target_publish_moment(show, finalization)
            if not due + timedelta(minutes=PUBLISH_STALL_MINUTES) <= now <= due + timedelta(hours=PUBLISH_WATCH_HOURS):
                continue
            steps = [("images_rendered", "graphics")]
            if show.get("captivate_show_id"):
                steps.append(("captivate_published", "Captivate"))
            steps.append(("website_published", "website"))
            stuck = []
            for key, label in steps:
                step = (episode.get("step_status") or {}).get(key) or {}
                if step.get("status") not in ("done", "degraded"):
                    stuck.append(f"{label} is {step.get('status') or 'pending'}" + (f" ({step['note'][:200]})" if step.get("note") else ""))
            key = f"publish-stalled:{episode['id']}"
            if not stuck or memory.already_sent(key):
                continue
            notify_failure(
                config, show["name"], "publish_watchdog",
                f"Episode {episode['id']} ({episode.get('episode_date', '')}) is not fully published "
                f"{int((now - due).total_seconds() // 60)} minutes after it was due: {'; '.join(stuck)}.",
            )
            try:
                memory.mark_sent(key)
            except OSError:
                logger.exception("Could not remember the stalled-publish alert for episode %s.", episode["id"])
        except Exception:
            logger.exception("Publish watchdog could not check episode %s (ignored).", episode.get("id"))
    return False


def index_refresh_due(show):
    """
    True once per weekday, from the show's own market snapshot time (a per-show
    setting, read in its own time zone), for any show with an index sheet
    configured (ng_index_sheet_url) - or immediately, regardless of time of day,
    if a manual 'refresh_index' pending action is waiting. Unlike this file's
    other *_due() helpers, there's no per-episode dimension here, so this
    takes/returns just the show. A show with no sheet configured is a valid,
    expected state (only Edtech has one today) - not an error, just nothing to do.
    """
    pending_actions = [
        a for a in show.get("pending_actions", []) or []
        if a.get("action") == "refresh_index" and a.get("status") == "pending"
    ]

    if not show.get("index_sheet_url"):
        return False, pending_actions

    if pending_actions:
        return True, pending_actions

    hour, minute, zone = edtech_index.snapshot_schedule(show)
    now = datetime.now(zone)
    if now.weekday() >= 5:  # Saturday/Sunday.
        return False, pending_actions

    if now < now.replace(hour=hour, minute=minute, second=0, microsecond=0):
        return False, pending_actions

    if show.get("index_last_refresh_date") == now.date().isoformat():
        return False, pending_actions

    return True, pending_actions


def process_index_refresh(wp, config, show):
    due, pending_actions = index_refresh_due(show)
    if not due:
        return

    try:
        snapshot = edtech_index.fetch_index_snapshot(show["index_sheet_url"])
        wp.publish_index_snapshot(show["id"], snapshot)
        for action in pending_actions:
            wp.update_action(show["id"], action["id"], "done")
        logger.info(
            "Refreshed the index for %s: %d constituent(s), total value %s.",
            show["name"], snapshot["constituent_count"], snapshot.get("total_index_value"),
        )
    except Exception as exc:
        # Deliberately does NOT touch ng_index_snapshot or ng_index_last_refresh_date -
        # a failed fetch must leave the last good snapshot in place (the site keeps
        # showing yesterday's real numbers, not a blank or broken page) while still
        # recording the failure itself so it's visible rather than silent.
        logger.exception("Index refresh failed for %s", show["name"])
        for action in pending_actions:
            wp.update_action(show["id"], action["id"], "failed")
        try:
            wp.update_show_meta(show["id"], {
                "ng_index_last_refresh_status": {
                    "status": "failed",
                    "at": datetime.now(timezone.utc).isoformat(),
                    "message": str(exc)[:500],
                },
            })
        except Exception:
            logger.exception("Also failed to record the index-refresh failure status for %s", show["name"])
        notify_failure(config, show["name"], "index_refresh", str(exc))


def website_publish_due(show, episode):
    # No pending-action/force handling here, unlike Captivate - Section 8.3 only
    # names script generation, image generation, and Captivate publish as needing
    # a manual trigger; website publishing isn't in that list.
    finalization = episode.get("finalization") or {}
    if finalization.get("state") != "finalized":
        return False

    step_status = episode.get("step_status") or {}

    # Same reasoning as captivate_publish_due(): images_rendered has no
    # synchronous just-in-time trigger from this code path, so it must be
    # checked here rather than attempted and left to fail confusingly.
    if step_status.get("images_rendered", {}).get("status", "pending") not in ("done", "degraded"):
        return False

    current = step_status.get("website_published", {}).get("status", "pending")
    if current in ("done", "degraded"):
        return False

    # The page (and the email that links to it) wait until the episode is live on Captivate: the page's player comes from it,
    # and on 2026-11-12 an email went out before the episode existed.
    if show.get("captivate_show_id") and step_status.get("captivate_published", {}).get("status", "pending") not in ("done", "degraded"):
        return False

    return datetime.now(timezone.utc) >= compute_target_publish_moment(show, finalization)


def verify_website_publish(permalink, episode_meta):
    """Full end-to-end verification (Section 6.2): re-fetch the live page and confirm
    it both returns and actually contains the expected content - never trust the
    creation call's own response alone."""
    if not permalink:
        raise RuntimeError("publish-website did not return a permalink.")

    # Custom User-Agent required - the account's own WAF (Imunify360) resets
    # the connection outright on requests' default UA before any response is
    # sent (RemoteDisconnected/"Connection aborted"), confirmed live
    # 2026-09-12 hitting this exact bare-requests.get() call. Same fix already
    # applied in wp_client.py/captivate_client.py's sessions, missed here
    # since this is the one plain requests.get() call outside either client.
    headers = {"User-Agent": "NetGainStudio-Pipeline/1.0 (+https://netgain.news)"}
    response = requests.get(permalink, timeout=30, headers=headers)
    if response.status_code != 200:
        raise RuntimeError(f"Re-fetching the published page returned {response.status_code}: {permalink}")

    title = episode_meta.get("ng_meta_aioseo_title") or ""
    if title and _normalize_wp_text(title) not in _normalize_wp_text(response.text):
        raise RuntimeError(f"Published page did not contain the expected title {title!r}: {permalink}")


# WordPress's wptexturize() (run on titles/content by default) converts straight
# quotes to smart/curly quotes, hyphens to en/em dashes, etc., and the raw HTML
# always entity-encodes & and non-ASCII characters on output - so a literal
# substring match between our stored plain-ASCII title and the live page's raw
# HTML source fails even when the title is genuinely, correctly present.
# Confirmed live (2026-09-14): a real episode's stored title contained
# "Illuminate's" (straight apostrophe) and "&"; the live page's raw HTML had
# "Illuminate&#8217;s" (curly-quote entity) and "&amp;" - both sides are
# normalized to the same plain-ASCII form before comparing, rather than
# weakening the check to something less specific.
_SMART_PUNCTUATION = {
    "‘": "'", "’": "'",  # smart single quotes -> straight apostrophe
    "“": '"', "”": '"',  # smart double quotes -> straight quote
    "–": "-", "—": "-",  # en/em dash -> hyphen
    "…": "...",  # ellipsis
}


def _normalize_wp_text(text):
    text = html.unescape(text)
    for smart, plain in _SMART_PUNCTUATION.items():
        text = text.replace(smart, plain)
    return text


def point_captivate_at_page(wp, captivate, config, show, episode_id, permalink):
    """Gives the Captivate episode its page on the website as its own address, so a feed reader's item opens the story and not
    the show page. Never raises: the episode is already live everywhere, so a failure here is an alert, not a failed step."""
    cap_id = (wp.get_episode(episode_id).get("meta", {}).get("ng_url_captivate") or "").rsplit("/", 1)[-1]
    if not (captivate and cap_id and permalink and show.get("captivate_show_id")):
        return
    try:
        outcome = set_episode_link(captivate, show["captivate_show_id"], cap_id, permalink)
        logger.info("Captivate episode %s address %s (%s).", cap_id, outcome, permalink)
    except Exception as exc:
        logger.exception("Could not set the Captivate address of episode %s", episode_id)
        notify_failure(config, show["name"], "captivate_link", f"Captivate episode {cap_id} is live but its address was not set to {permalink}: {exc}")


def publish_episode_to_website(wp, client, config, show, episode, captivate=None):
    """Publishes (or refreshes) the episode's website page and, once Captivate is live too, the signature strip; never raises."""
    episode_id = episode["id"]
    step_status = episode.get("step_status") or {}
    metadata_status = step_status.get("metadata_generated", {}).get("status", "pending")

    try:
        if metadata_status not in ("done", "degraded"):
            generate_metadata(wp, client, show, episode_id, config=config)

        wp.update_step(episode_id, "website_published", "in_progress")
        if captivate is not None:    # the email must show the length Captivate serves
            meta_now = wp.get_episode(episode_id).get("meta", {})
            if meta_now.get("ng_url_captivate"):
                # No waiting: with dynamic ad slots Captivate makes no processed copy of the audio, so there is nothing to wait for.
                record_audio_seconds(wp, captivate, episode_id, meta_now["ng_url_captivate"].rsplit("/", 1)[-1])
        result = wp.publish_website(episode_id)
        verify_website_publish(result.get("permalink"), wp.get_episode(episode_id).get("meta", {}))
        wp.update_step(episode_id, "website_published", "done")
        logger.info("Published episode %s to the website for %s.", episode_id, show["name"])
        point_captivate_at_page(wp, captivate, config, show, episode_id, result.get("permalink"))
        refresh_strip_when_live(wp, show, episode_id)    # the founder's email signature shows the latest newscast, once it is live everywhere it links
    except Exception as exc:
        logger.exception("Website publish failed for episode %s (%s)", episode_id, show["name"])
        wp.update_step(episode_id, "website_published", "failed", note=str(exc)[:500])
        notify_failure(config, show["name"], "website_published", str(exc))


def process_website_publishes(wp, client, config, show, captivate=None):
    """Returns True if any episode was worked on."""
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        if not website_publish_due(show, episode):
            continue
        acted = True
        publish_episode_to_website(wp, client, config, show, episode, captivate)
    return acted


def youtube_publish_due(show, episode):
    """
    Returns None | "upload" | "verify". Unlike Captivate/website, which
    verify synchronously within one tick pass, YouTube's real processing
    delay means upload and verification are genuinely two separate tick
    passes over the same youtube_published step.
    """
    if not show.get("youtube_channel_id"):
        return None  # no YouTube channel connected - a valid, expected state (Section 6.3).

    step_status = episode.get("step_status") or {}
    current = step_status.get("youtube_published", {}).get("status", "pending")

    # Always verify, never re-upload, once a video is (or might be) already in
    # flight - the cost of a race here is a duplicate PUBLIC video, not a
    # retried API call, unlike every other retry in this pipeline.
    if current == "in_progress":
        return "verify"

    finalization = episode.get("finalization") or {}
    if finalization.get("state") != "finalized":
        return None

    pending = [
        a
        for a in show.get("pending_actions", []) or []
        if a.get("action") == "publish_youtube" and a.get("status") == "pending"
    ]
    forced = any(a.get("force") for a in pending)

    if current in ("done", "degraded", "failed") and not forced:
        return None

    # Same reasoning as captivate_publish_due()/website_publish_due(): checked
    # here because WordPress's server-side prerequisite enforcement would
    # otherwise silently strand a blocked transition at "pending" with no
    # alert ever firing.
    if step_status.get("images_rendered", {}).get("status", "pending") not in ("done", "degraded"):
        return None

    if datetime.now(timezone.utc) < compute_target_publish_moment(show, finalization):
        return None

    # Deliberately sequenced after Captivate and website (2026-09-30, see
    # YOUTUBE_PUBLISH_DELAY_MINUTES above) - not optional even on a forced
    # manual trigger, since the real reason for this gate (a website URL
    # safe to put in the YouTube description) doesn't exist until website
    # has actually published, regardless of who asked for the publish.
    captivate_step = step_status.get("captivate_published", {})
    website_step = step_status.get("website_published", {})
    if captivate_step.get("status") not in ("done", "degraded"):
        return None
    if website_step.get("status") not in ("done", "degraded"):
        return None

    site_zone = show_zone(show, "site_timezone")
    captivate_at = _parse_site_local_at(captivate_step.get("at"), site_zone)
    website_at = _parse_site_local_at(website_step.get("at"), site_zone)
    if captivate_at is None or website_at is None:
        return None  # done/degraded should always carry an 'at' - don't crash if it somehow doesn't.

    ready_at = max(captivate_at, website_at) + timedelta(minutes=YOUTUBE_PUBLISH_DELAY_MINUTES)
    if datetime.now(timezone.utc) < ready_at:
        return None

    return "upload"


def _minutes_since(iso_timestamp):
    if not iso_timestamp:
        return None
    started = datetime.fromisoformat(iso_timestamp)
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - started).total_seconds() / 60


def build_final_youtube_description(ai_description, website_url, boilerplate, hashtags=(), chapters_text=""):
    """
    Assembles the actual text sent to YouTube: the AI-written hook, then a code-inserted (never AI-authored, never
    operator-typed) link to the episode's real website page, the rest of the AI's text (the ALSO TODAY list), the
    chapters if the episode has measured ones, the show's own fixed footer, and the hashtags last (see
    youtube_copy.assemble_description). Built here, at actual upload time - not baked into the stored
    ng_meta_youtube_description at metadata-generation time, since metadata can be generated by whichever publish
    path needs it first, often before website_url exists. youtube_publish_due()'s sequencing gate (Captivate and
    website both done, plus a buffer) is what makes website_url safe to assume present by the time this actually
    runs.
    """
    return assemble_description(ai_description, website_url, boilerplate, hashtags, chapters_text)


def youtube_chapters(wp, config, show, episode_id, meta):
    """
    [(start, title, end)] for the episode, or [] when it has none. Never raises and never holds an upload back: chapters
    are an extra, and a wrong timestamp on a public video is worse than none, so any doubt (the speech service off, a
    story that cannot be found, chapters too close together) simply means no chapters. Worked out once from the saved
    script and audio and stored on the episode (ng_chapters), so the retry of a failed upload and the clips cut from it
    all use the same times. Off unless YOUTUBE_CHAPTERS is set (config.py).
    """
    if not (config or {}).get("YOUTUBE_CHAPTERS"):
        return []
    try:
        stored = meta.get("ng_chapters")
        chapters = json.loads(stored) if isinstance(stored, str) and stored.strip() else None
        if not chapters:
            chapters = audio_alignment.chapters_for_episode(wp, config, show["name"], meta, ffmpeg_path())
            wp.update_episode_meta(episode_id, {"ng_chapters": json.dumps([[c[0], c[1], c[2]] for c in chapters]), "ng_chapters_note": ""})
            logger.info("Worked out %d chapters for episode %s.", len(chapters), episode_id)
        return [(float(c[0]), str(c[1]), float(c[2])) for c in chapters]
    except Exception as exc:
        logger.warning("No chapters for episode %s: %s", episode_id, exc)
        try:
            wp.update_episode_meta(episode_id, {"ng_chapters_note": str(exc)[:300]})
        except Exception:
            pass
        return []


def youtube_chapters_block(wp, config, show, episode_id, meta):
    """The CHAPTERS block for the YouTube description, or "" (see youtube_chapters)."""
    chapters = youtube_chapters(wp, config, show, episode_id, meta)
    return audio_alignment.chapters_text(chapters) if chapters else ""


def youtube_hashtags_for(show, meta):
    """The show's own hashtags first (YouTube shows the first three above the title), then the episode's topic hashtags, six at most."""
    return linkedin_post.choose_hashtags(show.get("youtube_hashtags") or [], meta.get("ng_entities") or [], limit=YOUTUBE_MAX_HASHTAGS)


def build_youtube_upload_status(show):
    """
    The `status` part sent with videos.insert. Pure function so it can be
    unit-tested - this dict was previously built inline and nothing locked
    its contents in.
    """
    return {
        # Section 13: test shows go to an unlisted (not fully private)
        # upload - off search/recommendations, but the watch URL still
        # works for manual end-to-end verification.
        "privacyStatus": "unlisted" if show.get("is_test") else "public",
        # FLAG: appears required, not optional, per live discovery during
        # planning - uploads can be blocked/flagged without an explicit
        # made-for-kids declaration. Verify against live docs.
        "selfDeclaredMadeForKids": False,
        # Explicitly declared, not left unset (2026-10-02): YouTube was
        # auto-labeling some episodes as AI-generated when this said nothing
        # - confirmed on two real videos, one of which cleared only after a
        # manual "not AI" declaration in YouTube Studio. status.
        # containsSyntheticMedia is the API's own field for that Studio
        # toggle (verified against the videos resource docs, writable on
        # videos.insert). The show's audio is a human-recorded host and the
        # script is human-edited; the image is illustrative art, not a
        # realistic depiction of a real person or event (see image_prompt.py's
        # real-people/real-places rules) - so False is the accurate answer.
        "containsSyntheticMedia": False,
        "license": "youtube",
        "embeddable": True,
    }


def upload_episode_to_youtube(wp, client, config, show, episode_id, meta):
    step_status = meta.get("ng_step_status", {}) or {}
    metadata_status = step_status.get("metadata_generated", {}).get("status", "pending")
    if metadata_status not in ("done", "degraded"):
        generate_metadata(wp, client, show, episode_id, config=config)
        meta = wp.get_episode(episode_id).get("meta", {})

    title = meta.get("ng_meta_youtube_title", "")
    chapters = youtube_chapters(wp, config, show, episode_id, meta)
    description = build_final_youtube_description(
        meta.get("ng_meta_youtube_description", ""),
        meta.get("ng_url_website", ""),
        show.get("youtube_description_boilerplate", ""),
        youtube_hashtags_for(show, meta),
        audio_alignment.chapters_text(chapters) if chapters else "",
    )
    tags = meta.get("ng_meta_youtube_tags", []) or []

    image_id = meta.get("ng_image_16x9_id")
    audio_id = meta.get("ng_audio_attachment_id")
    if not image_id or not audio_id:
        raise RuntimeError("Episode is missing its 16:9 image or audio attachment - cannot build a video.")

    thumbnail_bytes = wp.download_binary(wp.get_attachment_url(image_id))

    failures = evaluate_youtube_checklist(title, description, tags, thumbnail_bytes, show["name"])
    if failures:
        # Specific, named criteria (Section 1's "fail loudly and specifically"),
        # never a generic error - checked, and failed, before any in_progress
        # transition or ffmpeg work, so the dashboard never flashes blue for
        # work that never actually started.
        raise RuntimeError("Pre-publish checklist failed: " + "; ".join(failures))

    wp.update_step(episode_id, "youtube_published", "in_progress")

    access_token = wp.get_youtube_access_token(show["id"])["access_token"]
    service = yt.build_service(access_token)

    # Cheap (1-unit), high-value safety check - a mis-wired connection
    # publishing one client's episode to another client's channel would be
    # the single worst failure mode this multi-tenant system could produce.
    actual_channel_id = yt.get_own_channel_id(service)
    if actual_channel_id != show.get("youtube_channel_id"):
        raise RuntimeError(
            f"Minted access token's channel ({actual_channel_id}) does not match this "
            f"show's stored channel ({show.get('youtube_channel_id')}) - refusing to "
            "upload. This needs a human operator to check the show's YouTube connection."
        )

    # UTC, written by this process before upload begins - not derived from
    # ng_step_status's site-local timestamp (same timezone-ambiguity class as
    # the Captivate `date` field incident this codebase already hit once).
    wp.update_episode_meta(
        episode_id, {"ng_youtube_upload_started_at": datetime.now(timezone.utc).isoformat()}
    )

    audio_url = wp.get_attachment_url(audio_id)
    audio_bytes = wp.download_binary(audio_url)
    audio_filename = audio_url.rsplit("/", 1)[-1] or "episode.mp3"
    audio_extension = audio_filename.rsplit(".", 1)[-1] if "." in audio_filename else "mp3"

    with tempfile.TemporaryDirectory() as workdir:
        video_path, _duration = render_still_video(
            thumbnail_bytes, audio_bytes, workdir, audio_extension=audio_extension
        )

        snippet = {
            "title": title,
            "description": description,
            "tags": tags,
            # FLAG: "25" (News & Politics) is this build's best guess, not
            # verified against live docs, and may not suit every future show's
            # actual subject matter - verify/reconsider per-show if this ever
            # onboards a genuinely different vertical.
            "categoryId": "25",
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        }
        status = build_youtube_upload_status(show)

        video_id = yt.upload_video(service, video_path, snippet, status)
        _remember_wording(wp, episode_id, {"ng_youtube_description_live": description})
        # Written immediately - this is the one piece of state that makes the
        # two-phase upload/verify flow resumable at all if this process dies
        # right after the upload succeeds.
        wp.update_episode_meta(episode_id, {"ng_youtube_video_id": video_id})
        logger.info("Uploaded episode %s to YouTube as video %s for %s.", episode_id, video_id, show["name"])
        if chapters and show["id"] in (config.get("YOUTUBE_CLIPS_SHOWS") or ()):
            # Only a note: the clips themselves are made by a later phase, after the email and LinkedIn post, one per pass,
            # so nothing about them can hold up or fail this episode.
            youtube_clips.queue_episode(show["id"], episode_id, video_id)

        thumbnail_path = Path(workdir) / "thumbnail.jpg"
        thumbnail_path.write_bytes(thumbnail_bytes)
        try:
            yt.set_thumbnail(service, video_id, str(thumbnail_path))
            wp.update_episode_meta(episode_id, {"ng_youtube_thumbnail_error": ""})
        except Exception as exc:
            # Caught separately, deliberately - the video is already public,
            # so a thumbnail failure (almost always: channel not phone-
            # verified) degrades the eventual resolution, it does not fail
            # the whole step the way a checklist or upload failure does.
            logger.warning(
                "Setting YouTube thumbnail failed for video %s (%s): %s", video_id, show["name"], exc
            )
            wp.update_episode_meta(episode_id, {"ng_youtube_thumbnail_error": str(exc)[:500]})

    # Step stays in_progress here - resolve_youtube_processing() settles it
    # to done/degraded/failed on a later tick once YouTube's own processing
    # actually completes.


def retry_youtube_thumbnail(wp, service, episode_id, video_id, meta):
    """
    One more try at the custom thumbnail once YouTube has finished processing the video; returns the
    remaining error text, or "" if the thumbnail is now set (and clears the stored error).

    Added 2026-10-07: the thumbnail call made seconds after the upload came back 403 "forbidden" for
    episode 317 although the channel, its verification and the token's scopes were all fine - an
    identical call five hours later succeeded. YouTube can refuse thumbnails.set on a video it has only
    just created, so a failure at upload time is treated as possibly transient and retried here, on a
    later tick, before the step is settled as degraded.
    """
    try:
        image_id = meta.get("ng_image_16x9_id")
        image = wp.download_binary(wp.get_attachment_url(image_id))
        with tempfile.TemporaryDirectory() as workdir:
            path = Path(workdir) / "thumbnail.jpg"
            path.write_bytes(image)
            yt.set_thumbnail(service, video_id, str(path))
    except Exception as exc:
        logger.warning("Retrying the YouTube thumbnail for video %s still failed: %s", video_id, exc)
        return str(exc)[:500]
    wp.update_episode_meta(episode_id, {"ng_youtube_thumbnail_error": ""})
    logger.info("YouTube thumbnail for video %s set on retry.", video_id)
    return ""


def resolve_youtube_processing(wp, config, show, episode_id, meta):
    video_id = meta.get("ng_youtube_video_id") or ""
    started_raw = meta.get("ng_youtube_upload_started_at") or ""

    if not video_id:
        # Genuinely ambiguous: either an upload is mid-flight in another
        # process right now, or a process died before ever recording a video
        # id. Only the latter is actionable, and only past a real stall
        # window - a normal upload of a real newscast video can itself take
        # a few minutes.
        elapsed = _minutes_since(started_raw)
        if elapsed is None or elapsed < YOUTUBE_UPLOAD_STALL_MINUTES:
            return
        raise RuntimeError(
            f"An upload was started at {started_raw} but no YouTube video id was ever "
            f"recorded, and it has been stalled for over {YOUTUBE_UPLOAD_STALL_MINUTES} "
            "minutes. Check this channel's YouTube Content page for an orphaned or "
            "partial upload BEFORE retrying, so a retry can't publish a duplicate."
        )

    access_token = wp.get_youtube_access_token(show["id"])["access_token"]
    service = yt.build_service(access_token)
    state = yt.get_video_state(service, video_id)

    if not state["exists"]:
        raise RuntimeError(f"YouTube video {video_id} no longer exists on the channel (videos.list returned no items).")

    if state["upload_status"] == "rejected":
        raise RuntimeError(f"YouTube rejected video {video_id}: {state['rejection_reason'] or 'no reason given'}.")
    if state["upload_status"] == "failed":
        raise RuntimeError(f"YouTube reported video {video_id} failed: {state['failure_reason'] or 'no reason given'}.")

    if state["upload_status"] != "processed":
        # Still genuinely processing - an external delay outside our control
        # (Section 6.3), not a failure. Only resolved to failed once stuck
        # past a real timeout, so the dashboard doesn't stay blue forever.
        elapsed = _minutes_since(started_raw)
        if elapsed is not None and elapsed >= YOUTUBE_PROCESSING_TIMEOUT_MINUTES:
            raise RuntimeError(
                f"YouTube video {video_id} is still {state['upload_status']!r} after "
                f"{YOUTUBE_PROCESSING_TIMEOUT_MINUTES} minutes - treating as failed rather "
                "than leaving this step in progress indefinitely."
            )
        return  # leave it in_progress; a later tick checks again.

    # Full end-to-end verification (Section 9): re-fetch and confirm before
    # writing the public URL - never write it speculatively from the upload
    # call's own success response alone.
    expected_title = meta.get("ng_meta_youtube_title", "")
    if expected_title and state["title"] != expected_title:
        raise RuntimeError(
            f"Verification failed: YouTube's title for video {video_id} "
            f"({state['title']!r}) does not match what was uploaded ({expected_title!r})."
        )

    wp.update_episode_meta(episode_id, {"ng_url_youtube": yt.watch_url(video_id)})

    thumbnail_error = meta.get("ng_youtube_thumbnail_error") or ""
    if thumbnail_error:
        thumbnail_error = retry_youtube_thumbnail(wp, service, episode_id, video_id, meta)
    if thumbnail_error:
        wp.update_step(episode_id, "youtube_published", "degraded", note=f"Thumbnail could not be set: {thumbnail_error[:400]}")
    else:
        wp.update_step(episode_id, "youtube_published", "done")
    logger.info("YouTube video %s for episode %s (%s) confirmed live.", video_id, episode_id, show["name"])


def publish_episode_to_youtube(wp, client, config, show, episode, mode, pending):
    """Uploads the episode to YouTube (mode 'upload') or checks on a video already in flight (mode 'verify'); never raises."""
    episode_id = episode["id"]

    try:
        full_episode = wp.get_episode(episode_id)
        meta = full_episode.get("meta", {})

        # Safety rule: a force-triggered re-publish must never re-upload
        # once a video id already exists, regardless of how "upload" was
        # reached - that is exactly how a duplicate public video gets
        # published. Re-check instead.
        if mode == "upload" and meta.get("ng_youtube_video_id"):
            mode = "verify"

        if mode == "upload":
            upload_episode_to_youtube(wp, client, config, show, episode_id, meta)
        else:
            resolve_youtube_processing(wp, config, show, episode_id, meta)

        for action in pending:
            wp.update_action(show["id"], action["id"], "done")
    except Exception as exc:
        logger.exception("YouTube publish failed for episode %s (%s)", episode_id, show["name"])
        wp.update_step(episode_id, "youtube_published", "failed", note=str(exc)[:500])
        for action in pending:
            wp.update_action(show["id"], action["id"], "failed")
        notify_failure(config, show["name"], "youtube_published", str(exc))


def process_youtube_publishes(wp, client, config, show):
    """Returns True if any episode was worked on."""
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        mode = youtube_publish_due(show, episode)
        if mode is None:
            continue
        acted = True
        pending = [
            a
            for a in show.get("pending_actions", []) or []
            if a.get("action") == "publish_youtube" and a.get("status") == "pending"
        ]
        publish_episode_to_youtube(wp, client, config, show, episode, mode, pending)
    return acted


# --- email through Kit (2026-11-06) ------------------------------------------------------------------------------
# The last step of an episode: once its website page is live, the pipeline creates the daily email in Kit (scheduled a minute
# or two ahead). It never waits for, or depends on, YouTube (or Captivate): whatever YouTube is doing or fails to do cannot
# hold the email back. The roundup is a show-level weekly job with no episode behind it.

# A Kit or feed hiccup is retried every pass for this long after the email became due (the website page going live), then reported.
KIT_RETRY_WINDOW_MINUTES = 10


def _kit_pending_actions(show, episode):
    """Manual 'Send email' requests still waiting for this episode (matched by its date when the request carries one)."""
    return [
        a for a in show.get("pending_actions", []) or []
        if a.get("action") == "send_kit_email" and a.get("status") == "pending"
        and (not a.get("episode_date") or a.get("episode_date") == episode.get("episode_date"))
    ]


def kit_email_due(show, episode, now=None):
    """
    True when this episode's daily email should be made now: the episode's website page is live (the email links there) and
    the episode went live after Kit sending was switched on, so switching it on can never email old episodes. Nothing about
    YouTube (or Captivate) is consulted: it can be pending, stuck, failed or finished and the email goes out regardless.
    A manual "Send email" request lifts the switch-on bound, and is the only way to retry a failed email.
    """
    kit = show.get("kit") or {}
    if not kit.get("enabled"):
        return False
    now = now or datetime.now(timezone.utc)
    step_status = episode.get("step_status") or {}
    forced = bool(_kit_pending_actions(show, episode))

    if step_status.get("kit_emailed", {}).get("status", "pending") in ("done", "degraded", "failed") and not forced:
        return False
    if (episode.get("finalization") or {}).get("state") != "finalized":
        return False

    website = step_status.get("website_published", {})
    if website.get("status") not in ("done", "degraded"):
        return False
    site_zone = show_zone(show, "site_timezone")
    website_at = _parse_site_local_at(website.get("at"), site_zone)
    if website_at is None:
        return False

    if not forced:
        since = _parse_site_local_at(kit.get("since"), site_zone)
        if since is None or website_at < since:
            return False
    return True


def _fail_kit_email(wp, config, show, episode_id, message, pending):
    wp.update_step(episode_id, "kit_emailed", "failed", note=message[:500])
    for action in pending:
        wp.update_action(show["id"], action["id"], "failed")
    notify_failure(config, show["name"], "kit_emailed", message)


def send_episode_email(wp, kit_client, config, show, episode, pending, now=None):
    """
    Makes the episode's daily email in Kit, once. Never raises. Safe to run again after any failure, a crash or a manual
    re-run: it looks for the email it already made (by the marker in its description) before making one.
    """
    episode_id = episode["id"]
    kit = show["kit"]
    now = now or datetime.now(timezone.utc)
    marked_in_progress = False
    try:
        problem = kit_email.check_daily_settings(kit)
        if problem is None and kit_client is None:
            problem = "Kit sending is on but KIT_API_KEY is not set on the server."
        if problem:
            _fail_kit_email(wp, config, show, episode_id, problem, pending)
            return

        step_status = episode.get("step_status") or {}
        site_zone = show_zone(show, "site_timezone")
        website_at = _parse_site_local_at(step_status.get("website_published", {}).get("at"), site_zone)
        if not pending and website_at is not None and now - website_at > kit_email.DAILY_STALE_AFTER:
            hours = int((now - website_at).total_seconds() // 3600)
            _fail_kit_email(wp, config, show, episode_id,
                            f"Not sent: the episode went live {hours} hours ago, too late for a daily email. Use Send email on the episode screen to send it anyway.", pending)
            return

        full = wp.get_episode(episode_id)
        meta = full.get("meta", {})

        existing = kit_client.find_broadcast(kit_email.episode_marker(episode_id))
        if existing:
            if existing.get("status") == "draft":
                _fail_kit_email(wp, config, show, episode_id,
                                f"Kit already holds an unsent draft (broadcast {existing.get('id')}) for this episode. Send or delete it in Kit, then use Send email again.", pending)
                return
            _record_kit_email(wp, show, episode_id, existing, pending, adopted=True)
            return

        permalink = meta.get("ng_url_website") or ""
        item = kit_email.item_for_page(kit_email.fetch_feed(kit["feed_url"], now), permalink)
        if item is None:
            raise kit_email.KitEmailError(f"The email feed does not list the episode page yet: {permalink or '(no page address recorded)'}")

        payload = kit_email.daily_payload(kit, show["name"], {"id": episode_id, "meta": meta}, item, now)
        wp.update_step(episode_id, "kit_emailed", "in_progress")
        marked_in_progress = True
        broadcast = kit_client.create_broadcast(**payload)
        _remember_wording(wp, episode_id, {"ng_kit_subject": payload["subject"], "ng_kit_preview": payload.get("preview_text", "")})
        _record_kit_email(wp, show, episode_id, broadcast, pending, adopted=False, send_at=payload["send_at"])
    except (KitError, kit_email.KitEmailError, requests.exceptions.RequestException) as exc:
        transient = getattr(exc, "transient", True)    # the feed not yet listing the page, or a network fault, resolves by itself
        ready_at = _kit_ready_at(show, episode) or now
        if transient and now - ready_at < timedelta(minutes=KIT_RETRY_WINDOW_MINUTES):
            logger.warning("Kit email for episode %s (%s) not made yet, will retry: %s", episode_id, show["name"], exc)
            if marked_in_progress:
                _revert_in_progress(wp, episode_id)
            return
        logger.exception("Kit email failed for episode %s (%s)", episode_id, show["name"])
        _fail_kit_email(wp, config, show, episode_id, str(exc), pending)
    except Exception as exc:
        logger.exception("Kit email failed for episode %s (%s)", episode_id, show["name"])
        _fail_kit_email(wp, config, show, episode_id, str(exc), pending)


def _kit_ready_at(show, episode):
    """When the email became due: the website page going live. The retry window for a Kit or feed hiccup counts from here."""
    website = (episode.get("step_status") or {}).get("website_published", {})
    return _parse_site_local_at(website.get("at"), show_zone(show, "site_timezone"))


def _revert_in_progress(wp, episode_id):
    """A retryable hiccup puts the step back to pending, so the dashboard does not show a stuck 'in progress'."""
    try:
        wp.update_step(episode_id, "kit_emailed", "pending")
    except Exception:
        logger.warning("Could not reset the Kit email step for episode %s.", episode_id, exc_info=True)


def _record_kit_email(wp, show, episode_id, broadcast, pending, adopted, send_at=None):
    broadcast_id = str(broadcast.get("id") or "")
    when = send_at or broadcast.get("send_at") or "now"
    note = (f"Already in Kit (broadcast {broadcast_id}, {broadcast.get('status') or 'scheduled'})." if adopted
            else f"Created in Kit (broadcast {broadcast_id}) to send at {when}.")
    wp.update_step(episode_id, "kit_emailed", "done", note=note)
    try:
        wp.update_episode_meta(episode_id, {"ng_kit_broadcast_id": broadcast_id})
    except Exception:
        logger.warning("Could not record Kit broadcast %s on episode %s; the step is done and the marker in Kit prevents a repeat.", broadcast_id, episode_id, exc_info=True)
    for action in pending:
        wp.update_action(show["id"], action["id"], "done")
    logger.info("Kit email for episode %s (%s): broadcast %s. %s", episode_id, show["name"], broadcast_id, note)


def process_kit_emails(wp, kit_client, config, show):
    """Returns True if any episode was worked on."""
    if not (show.get("kit") or {}).get("enabled"):
        return False
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        if not kit_email_due(show, episode):
            continue
        acted = True
        send_episode_email(wp, kit_client, config, show, episode, _kit_pending_actions(show, episode))
    return acted


# --- LinkedIn (2026-11-20) -------------------------------------------------------------------------------------------------
# One post per episode on the show's LinkedIn page, once the website page is live (the post links there). Like the email, it
# waits for nothing else and nothing else waits for it. A creating call is never repeated blindly: before every attempt the
# page's recent posts are searched for one that already points at this episode's page (linkedin_client.find_post).

LINKEDIN_RETRY_WINDOW_MINUTES = 10
LINKEDIN_STALE_AFTER = timedelta(hours=12)
LINKEDIN_AMBIGUOUS_WAIT = timedelta(minutes=10)


def _linkedin_pending_actions(show, episode):
    """Manual 'Post to LinkedIn' requests still waiting for this episode (matched by its date when the request carries one)."""
    return [
        a for a in show.get("pending_actions", []) or []
        if a.get("action") == "post_linkedin" and a.get("status") == "pending"
        and (not a.get("episode_date") or a.get("episode_date") == episode.get("episode_date"))
    ]


def linkedin_post_due(show, episode):
    """
    True when this episode's LinkedIn post should be made now: the show posts to LinkedIn, the episode's website page is live,
    and the episode went live after posting was switched on (so switching it on can never post old episodes). A manual request
    lifts the switch-on bound, and is the only way to retry a failed post.
    """
    linkedin = show.get("linkedin") or {}
    if not linkedin.get("enabled"):
        return False
    step_status = episode.get("step_status") or {}
    forced = bool(_linkedin_pending_actions(show, episode))

    if step_status.get("linkedin_posted", {}).get("status", "pending") in ("done", "degraded", "failed") and not forced:
        return False
    if (episode.get("finalization") or {}).get("state") != "finalized":
        return False

    website = step_status.get("website_published", {})
    if website.get("status") not in ("done", "degraded"):
        return False
    site_zone = show_zone(show, "site_timezone")
    website_at = _parse_site_local_at(website.get("at"), site_zone)
    if website_at is None:
        return False

    if not forced:
        since = _parse_site_local_at(linkedin.get("since"), site_zone)
        if since is None or website_at < since:
            return False
    return True


def _fail_linkedin_post(wp, config, show, episode_id, message, pending):
    wp.update_step(episode_id, "linkedin_posted", "failed", note=message[:500])
    for action in pending:
        wp.update_action(show["id"], action["id"], "failed")
    notify_failure(config, show["name"], "linkedin_posted", message)


def _linkedin_status_message(exc):
    """What a LinkedIn error means for the person reading the dashboard."""
    if exc.status == 401:
        return "LinkedIn rejected the saved sign-in (it expired or was revoked). Sign in again with linkedin_tools.py, then use Post to LinkedIn on the episode screen. " + str(exc)
    if exc.status == 403:
        return "LinkedIn refused the post: the signed-in member must be an administrator of the page and the app must be approved to post for it. " + str(exc)
    return str(exc)


def _record_linkedin_post(wp, show, episode_id, post_urn, pending, adopted):
    note = f"Already on LinkedIn ({post_urn})." if adopted else f"Posted to LinkedIn ({post_urn})."
    wp.update_step(episode_id, "linkedin_posted", "done", note=note)
    try:
        wp.update_episode_meta(episode_id, {"ng_linkedin_post_urn": post_urn, "ng_linkedin_attempt": ""})
    except Exception:
        logger.warning("Could not record LinkedIn post %s on episode %s; the step is done and the page search prevents a repeat.", post_urn, episode_id, exc_info=True)
    for action in pending:
        wp.update_action(show["id"], action["id"], "done")
    logger.info("LinkedIn post for episode %s (%s): %s", episode_id, show["name"], note)


def _page_story_names(meta):
    try:
        stories = json.loads(meta.get("ng_page_content") or "{}").get("stories") or []
    except (TypeError, ValueError, AttributeError):
        return []
    return [" ".join(str(s.get("name") or "").split()) for s in stories if s.get("name")]


def _remember_wording(wp, episode_id, fields):
    """Keeps what a service was sent, so an editor sees and edits the real wording. Never gets in the way of publishing."""
    try:
        wp.update_episode_meta(episode_id, fields)
    except Exception:
        logger.warning("Could not record the wording sent for episode %s.", episode_id, exc_info=True)


def linkedin_text(config, show, meta, headline, link, generate_fn, now, network="LinkedIn"):
    """
    The post's words, as LinkedIn-formatted text: the operator's format (linkedin_copy), with the episode's reviewed
    story names (after the first) as its bullets and a freshly written opening sentence about the first. If the sentence cannot be written, the first story
    name opens the post. An episode with no story names gets the earlier format (the show notes). The operator is told
    about either stand-in.
    """
    hashtags = linkedin_post.choose_hashtags((show.get("linkedin") or {}).get("hashtags"), meta.get("ng_entities"))
    footer = linkedin_post.sponsor_footer((show.get("linkedin") or {}).get("sponsor"))
    names = _page_story_names(meta) or linkedin_copy.story_names(meta.get("ng_story_links"))
    episode_date = meta.get("ng_episode_date", "")

    def tell(what, reason):
        send_notice(config, f"Net Gain Studio: {network} post used a stand-in ({show['name']})",
                    f"The {network} post for the episode of {episode_date} {what}. Reason: {reason}")

    if names:
        opening = None
        try:
            if generate_fn is None:
                raise linkedin_copy.LinkedInCopyError("No writer is available.")
            opening = linkedin_copy.write_opening(generate_fn, show["name"], headline, meta.get("ng_script_final", ""))
        except Exception as exc:
            logger.exception("Could not write the LinkedIn opening for %s; using the first story name.", show["name"])
            tell("opens with the first story's name, because a new opening sentence could not be written", exc)
        # "Today" is only said on the episode's own day, in the zone the episode is dated in.
        same_day = episode_date == now.astimezone(show_zone(show, "script_timezone")).date().isoformat()
        return linkedin_post.format_commentary(linkedin_copy.assemble(opening, names, link, meta.get("ng_audio_seconds"), same_day), hashtags, footer=footer)

    if not meta.get("ng_meta_captivate_notes"):
        raise linkedin_post.LinkedInPostError("The episode has no story names or show notes to post.")
    tell("uses the earlier format (the show notes)", "the episode has no source stories")
    return linkedin_post.build_commentary(linkedin_post.notes_paragraphs(meta.get("ng_meta_captivate_notes")), link, hashtags, footer=footer)


def linkedin_picture(wp, meta):
    """
    The card's picture: the 1200x630 website art with the play button and length built in (linkedin_art). If it cannot
    be made, the 16:9 art as it is. None when the episode has no art.
    """
    if meta.get("ng_image_1200x630_id"):
        try:
            art = wp.download_binary(wp.get_attachment_url(meta["ng_image_1200x630_id"], original=True))
            return linkedin_art.build_linkedin_image(art, meta.get("ng_audio_seconds"))
        except Exception:
            logger.warning("Could not build the LinkedIn picture; using the 16:9 art.", exc_info=True)
    if meta.get("ng_image_16x9_id"):
        return wp.download_binary(wp.get_attachment_url(meta["ng_image_16x9_id"]))
    return None


def post_episode_to_linkedin(wp, linkedin_client, config, show, episode, pending, now=None, generate_fn=None):
    """Posts the episode to the show's LinkedIn page, once. Never raises. Safe to run again after any failure, crash or manual re-run."""
    episode_id = episode["id"]
    linkedin = show["linkedin"]
    now = now or datetime.now(timezone.utc)
    try:
        page_id = linkedin.get("page_id")
        if not page_id:
            _fail_linkedin_post(wp, config, show, episode_id, "LinkedIn posting is on, but the show has no LinkedIn page set on its setup screen.", pending)
            return
        if linkedin_client is None:
            _fail_linkedin_post(wp, config, show, episode_id, "LinkedIn posting is on, but the server has no LinkedIn sign-in saved. Run linkedin_tools.py to sign in, then use Post to LinkedIn on the episode screen.", pending)
            return
        if linkedin_client.expires_at is not None and linkedin_client.expires_at <= now.timestamp():
            _fail_linkedin_post(wp, config, show, episode_id, "The saved LinkedIn sign-in has expired. Sign in again with linkedin_tools.py, then use Post to LinkedIn on the episode screen.", pending)
            return

        step_status = episode.get("step_status") or {}
        site_zone = show_zone(show, "site_timezone")
        website_at = _parse_site_local_at(step_status.get("website_published", {}).get("at"), site_zone)
        if not pending and website_at is not None and now - website_at > LINKEDIN_STALE_AFTER:
            hours = int((now - website_at).total_seconds() // 3600)
            _fail_linkedin_post(wp, config, show, episode_id,
                                f"Not posted: the episode went live {hours} hours ago, too late for a daily post. Use Post to LinkedIn on the episode screen to post it anyway.", pending)
            return

        full = wp.get_episode(episode_id)
        meta = full.get("meta", {})
        permalink = meta.get("ng_url_website") or ""
        if meta.get("ng_linkedin_post_urn"):
            _record_linkedin_post(wp, show, episode_id, meta["ng_linkedin_post_urn"], pending, adopted=True)
            return

        author = linkedin_post.author_urn(page_id)
        attempted = bool(meta.get("ng_linkedin_attempt"))
        try:
            existing = linkedin_client.find_post(author, lambda post: linkedin_post.post_mentions_episode(post, permalink))
        except LinkedInError as exc:
            if attempted:
                # An earlier try may have posted and the page cannot be searched now: posting again could double it.
                _fail_linkedin_post(wp, config, show, episode_id,
                                    f"An earlier attempt may already have posted this episode, and LinkedIn's list of the page's posts could not be read to check ({exc}). Look at the page; if the post is there, nothing more is needed.", pending)
                return
            if exc.transient:
                raise
            logger.warning("Could not search the LinkedIn page for an existing post (%s); no earlier attempt is recorded, so posting.", exc)
            existing = None
        if existing:
            _record_linkedin_post(wp, show, episode_id, existing.get("id") or "(unknown id)", pending, adopted=True)
            return

        if not permalink:
            raise linkedin_post.LinkedInPostError("The episode has no website page address to link to.")
        link = linkedin_post.tag_link(permalink)
        title = meta.get("ng_meta_captivate_title") or full.get("title", {}).get("rendered", "")
        commentary = linkedin_text(config, show, meta, title, link, generate_fn, now)
        # An editor's wording, saved before the post went out, is what goes out.
        if "linkedin_text" in (meta.get("ng_edited_fields") or []) and meta.get("ng_linkedin_text"):
            commentary = newscast_updates.commentary_from_plain(meta["ng_linkedin_text"], linkedin.get("sponsor"))
        _remember_wording(wp, episode_id, {"ng_linkedin_text": newscast_updates.plain_from_commentary(commentary)})
        description = meta.get("ng_meta_website_excerpt") or meta.get("ng_meta_aioseo_description") or ""

        thumbnail_urn = None
        if meta.get("ng_image_1200x630_id") or meta.get("ng_image_16x9_id"):
            try:
                thumbnail_urn = linkedin_client.upload_image(author, linkedin_picture(wp, meta))
            except Exception as exc:
                if isinstance(exc, LinkedInError) and exc.transient:
                    raise
                logger.warning("The LinkedIn picture for episode %s could not be uploaded (%s); posting without it.", episode_id, exc)

        payload = linkedin_post.post_payload(author, commentary, link, title, description, thumbnail_urn)
        wp.update_step(episode_id, "linkedin_posted", "in_progress")
        wp.update_episode_meta(episode_id, {"ng_linkedin_attempt": now.isoformat()})
        try:
            post_urn = linkedin_client.create_post(payload)
        except LinkedInError as exc:
            if exc.status is not None and 400 <= exc.status < 500:
                if exc.status != 429:
                    wp.update_episode_meta(episode_id, {"ng_linkedin_attempt": ""})     # LinkedIn said no: nothing was created
                raise
            raise LinkedInError(f"LinkedIn did not confirm the post ({exc}). Check the page: if it is there, nothing more is needed; if not, use Post to LinkedIn on the episode screen (it checks for an existing post first).", status=exc.status) from exc
        _record_linkedin_post(wp, show, episode_id, post_urn, pending, adopted=False)
    except LinkedInError as exc:
        if exc.transient and now - (_linkedin_ready_at(show, episode) or now) < timedelta(minutes=LINKEDIN_RETRY_WINDOW_MINUTES):
            logger.warning("LinkedIn post for episode %s (%s) not made yet, will retry: %s", episode_id, show["name"], exc)
            _revert_linkedin_in_progress(wp, episode_id)
            return
        logger.exception("LinkedIn post failed for episode %s (%s)", episode_id, show["name"])
        _fail_linkedin_post(wp, config, show, episode_id, _linkedin_status_message(exc), pending)
    except Exception as exc:
        logger.exception("LinkedIn post failed for episode %s (%s)", episode_id, show["name"])
        _fail_linkedin_post(wp, config, show, episode_id, str(exc), pending)


def _linkedin_ready_at(show, episode):
    website = (episode.get("step_status") or {}).get("website_published", {})
    return _parse_site_local_at(website.get("at"), show_zone(show, "site_timezone"))


def _revert_linkedin_in_progress(wp, episode_id):
    try:
        wp.update_step(episode_id, "linkedin_posted", "pending")
    except Exception:
        logger.warning("Could not reset the LinkedIn step for episode %s.", episode_id, exc_info=True)


def warn_linkedin_sign_in(config, linkedin_client, memory=alert_memory, now=None):
    """Tells the operator, once a day, that the LinkedIn sign-in is missing or close to expiring (it lasts about 60 days)."""
    now = now if now is not None else time.time()
    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")
    if linkedin_client is None:
        problem = "No LinkedIn sign-in is saved on the server, so nothing can be posted. Run linkedin_tools.py to sign in."
    elif linkedin_client.expires_at is None:
        return
    else:
        left = linkedin_client.expires_at - now
        if left > linkedin_token.WARN_DAYS * 86400:
            return
        problem = ("The LinkedIn sign-in has expired. Sign in again with linkedin_tools.py." if left <= 0
                   else f"The LinkedIn sign-in expires in {int(left // 86400)} day(s). Sign in again with linkedin_tools.py before then.")
    key = f"linkedin-sign-in:{day}"
    if memory.already_sent(key):
        return
    if send_notice(config, "Net Gain Studio: LinkedIn sign-in needs attention", problem):
        try:
            memory.mark_sent(key)
        except OSError:
            logger.warning("Could not record the LinkedIn sign-in alert as sent.", exc_info=True)


def process_linkedin_posts(wp, linkedin_client, config, show, generate_fn=None):
    """Returns True if any episode was worked on."""
    if not (show.get("linkedin") or {}).get("enabled"):
        return False
    warn_linkedin_sign_in(config, linkedin_client)
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        if not linkedin_post_due(show, episode):
            continue
        acted = True
        post_episode_to_linkedin(wp, linkedin_client, config, show, episode, _linkedin_pending_actions(show, episode), generate_fn=generate_fn)
    return acted


def build_linkedin_client(config):
    """The client for the saved sign-in, or None when there is none."""
    record = linkedin_token.load_token()
    if record is None:
        return None
    return LinkedInClient(record["access_token"], expires_at=record["expires_at"], version=config.get("LINKEDIN_API_VERSION") or "202605")


def process_kit_weekly(wp, kit_client, config, show, now=None, memory=alert_memory):
    """
    The weekly roundup: once per week at the show's chosen day and time (a wall-clock time in its own zone). Lists every episode
    published since the previous one. Returns True if it did anything. Never raises.
    """
    kit = show.get("kit") or {}
    if not kit.get("enabled"):
        return False
    now = now or datetime.now(timezone.utc)
    name = show["name"]
    slot = None

    def once(key, message):
        """Tells the operator at most once per key."""
        try:
            if memory.already_sent(key):
                return
            notify_failure(config, name, "kit_weekly", message)
            memory.mark_sent(key)
        except Exception:
            logger.warning("Could not record the Kit weekly alert %s.", key, exc_info=True)

    try:
        state, slot, previous = kit_email.weekly_state(kit, now)
        if state == "off":
            problem = kit_email.check_weekly_settings(kit)
            if problem:
                once(f"kit-weekly-config:{show['id']}:{problem}", problem)
            return False
        if state == "handled":
            return False

        key = kit_email.slot_key(slot)
        if state in ("baseline", "missed"):
            wp.update_show_meta(show["id"], {"ng_kit_weekly_last_slot": key})
            if state == "missed":
                once(f"kit-weekly-missed:{show['id']}:{key}",
                     f"The weekly roundup for {key} was not sent: the background job was not running within {int(kit_email.WEEKLY_LATE_LIMIT.total_seconds() // 3600)} hours of its time.")
            else:
                logger.info("Kit weekly roundup for %s: starting from %s (nothing sent for it).", name, key)
            return True

        if kit_client is None:
            once(f"kit-weekly-key:{show['id']}", "Kit sending is on but KIT_API_KEY is not set on the server.")
            return False

        marker = kit_email.weekly_marker(show["id"], key)
        existing = kit_client.find_broadcast(marker)
        if existing:
            wp.update_show_meta(show["id"], {"ng_kit_weekly_last_slot": key})
            logger.info("Kit weekly roundup for %s (%s) is already in Kit (broadcast %s).", name, key, existing.get("id"))
            return True

        week = kit_email.episodes_in_window(kit_email.fetch_feed(kit["feed_url"], now), previous, slot)
        if not week:
            wp.update_show_meta(show["id"], {"ng_kit_weekly_last_slot": key})
            logger.info("Kit weekly roundup for %s (%s): no episodes this week, nothing sent.", name, key)
            return True

        payload = kit_email.weekly_payload(kit, show, week, slot, now)
        broadcast = kit_client.create_broadcast(**payload)
        wp.update_show_meta(show["id"], {"ng_kit_weekly_last_slot": key})
        logger.info("Kit weekly roundup for %s (%s): %d episode(s), broadcast %s, sends at %s.", name, key, len(week), broadcast.get("id"), payload["send_at"])
        return True
    except (KitError, kit_email.KitEmailError, requests.exceptions.RequestException) as exc:
        if getattr(exc, "transient", True):
            logger.warning("Kit weekly roundup for %s not sent yet, will retry: %s", name, exc)
            # Keep trying (the slot stays open for hours), but tell the operator once if it is still failing 10 minutes after its time.
            if slot is not None and now - slot.astimezone(timezone.utc) >= timedelta(minutes=KIT_RETRY_WINDOW_MINUTES):
                once(f"kit-weekly-trouble:{show['id']}:{kit_email.slot_key(slot)}", f"The weekly roundup is still not sent {KIT_RETRY_WINDOW_MINUTES} minutes after its time: {exc}")
            return False
        logger.exception("Kit weekly roundup failed for %s", name)
        try:
            wp.update_show_meta(show["id"], {"ng_kit_weekly_last_slot": kit_email.slot_key(kit_email.weekly_slots(kit, now)[0])})
        except Exception:
            logger.warning("Could not record the failed weekly slot.", exc_info=True)
        once(f"kit-weekly-failed:{show['id']}:{kit_email.slot_key(kit_email.weekly_slots(kit, now)[0])}", str(exc))
        return True
    except Exception as exc:
        logger.exception("Kit weekly roundup failed for %s", name)
        return False


def warn_photo_library_low(wp, config, show, episode_date):
    """
    The photo mode had to reuse a photo that was still resting because every usable one was. Tell the operator, at most
    once every three days per show, so topping up the library does not wait for the weekly note.
    """
    try:
        meta = wp.get_show(show["id"]).get("meta", {})
        last = meta.get("ng_photo_low_alert_last") or ""
        today = datetime.now(timezone.utc).date()
        if last and (today - datetime.fromisoformat(last).date()).days < 3:
            return
        stats = wp.get_photo_stats(show["id"], episode_date or today.isoformat())
        subject, body = photo_library.library_email(show["name"], stats)
        body = ("The newest episode's graphic had to reuse a photo that was still resting, because every usable photo "
                "was in its cooldown. Add photos soon.\n\n" + body)
        if send_notice(config, subject.replace("photo library", "PHOTOS NEEDED - photo library", 1), body):
            wp.update_show_meta(show["id"], {"ng_photo_low_alert_last": today.isoformat()})
    except Exception:
        logger.exception("Could not send the low photo-library warning for %s", show["name"])


def process_photo_tagging(wp, client, config, show, limit=4):
    """
    Newly uploaded photos arrive untagged (status pending_tags). Each tick tags a few: a vision pass writes tags, topics,
    who is visible, the focal point and a description, and makes the photo ready to use. A photo whose file cannot be
    read is retired with a note for the operator (a picture that merely does not look like a photograph is kept and
    flagged, since a human chose it); a transient API failure
    simply leaves it pending for the next tick.
    """
    library = wp.list_photos(show["id"])
    pending = [p for p in library.get("photos", []) if p.get("status") == "pending_tags"][:limit]
    for photo in pending:
        try:
            original = wp.get_photo_file(photo["id"])
            fields = photo_library.tag_photo(lambda **kwargs: anthropic_generate(client, **kwargs), original)
        except (OSError, ValueError) as exc:       # unreadable image (PIL errors are OSError subclasses)
            logger.warning("Photo %s could not be read for tagging: %s", photo["id"], exc)
            wp.update_photo(photo["id"], {"status": "retired", "flags": ["needs_review"], "description": "The file could not be read as an image."})
            continue
        except Exception:
            logger.exception("Tagging photo %s failed (will retry next tick)", photo["id"])
            continue
        wp.update_photo(photo["id"], fields)
        logger.info("Tagged photo %s for %s: %s / %s", photo["id"], show["name"], fields["tags"], fields["people"])


def process_photo_digest(wp, config, show):
    """The weekly photo-library note: Monday from 08:00 in the WordPress site timezone, once per day, for shows in photo mode."""
    now = datetime.now(show_zone(show, "site_timezone"))
    if now.weekday() != 0 or now.hour < 8:
        return
    meta = wp.get_show(show["id"]).get("meta", {})
    today = now.date().isoformat()
    if meta.get("ng_image_mode") != "photos" or meta.get("ng_photo_digest_last_sent") == today:
        return
    stats = wp.get_photo_stats(show["id"], today)
    subject, body = photo_library.library_email(show["name"], stats)
    if send_notice(config, subject, body):
        wp.update_show_meta(show["id"], {"ng_photo_digest_last_sent": today})


def run_phase(wp, show, label, phase, *args, refresh=False):
    """
    Runs one stage of a show's pass. A stage that did something re-reads the in-flight episodes' state first, so the
    next stage in this same pass sees what it just did (images done -> Captivate, Captivate done -> website) instead of
    waiting for the next pass (`refresh` forces that re-read for a stage that changes episodes without reporting it).
    One stage failing never stops the others.
    """
    try:
        acted = phase(*args)
    except Exception:
        logger.exception("Error in %s for %s", label, show["name"])
        return
    if acted or refresh:
        refresh_in_flight(wp, show)


def refresh_in_flight(wp, show):
    """Re-reads each in-flight episode's step status and finalization from WordPress, in place."""
    for episode in show.get("in_flight_episodes", []) or []:
        try:
            meta = wp.get_episode(episode["id"]).get("meta", {})
        except Exception:
            logger.warning("Could not re-read episode %s; its next stage waits for the next pass.", episode["id"], exc_info=True)
            continue
        episode["step_status"] = meta.get("ng_step_status") or episode.get("step_status")
        episode["finalization"] = meta.get("ng_finalization") or episode.get("finalization")


# --- Facebook (2026-12-29) -------------------------------------------------------------------------------------------------
# One link post per episode on the show's Facebook Page, under the same rules as the LinkedIn post: once the website page is
# live, only for episodes that went live after posting was switched on, never twice (the Page's recent posts are searched
# before every attempt), and never held up by or holding up anything else.

FACEBOOK_RETRY_WINDOW_MINUTES = 10
FACEBOOK_STALE_AFTER = timedelta(hours=12)


def _facebook_pending_actions(show, episode):
    """Manual 'Post to Facebook' requests still waiting for this episode (matched by its date when the request carries one)."""
    return [
        a for a in show.get("pending_actions", []) or []
        if a.get("action") == "post_facebook" and a.get("status") == "pending"
        and (not a.get("episode_date") or a.get("episode_date") == episode.get("episode_date"))
    ]


def facebook_post_due(show, episode):
    """True when this episode's Facebook post should be made now. A manual request lifts the switch-on bound and retries a failed post."""
    facebook = show.get("facebook") or {}
    if not facebook.get("enabled"):
        return False
    step_status = episode.get("step_status") or {}
    forced = bool(_facebook_pending_actions(show, episode))

    if step_status.get("facebook_posted", {}).get("status", "pending") in ("done", "degraded", "failed") and not forced:
        return False
    if (episode.get("finalization") or {}).get("state") != "finalized":
        return False

    website = step_status.get("website_published", {})
    if website.get("status") not in ("done", "degraded"):
        return False
    site_zone = show_zone(show, "site_timezone")
    website_at = _parse_site_local_at(website.get("at"), site_zone)
    if website_at is None:
        return False

    if not forced:
        since = _parse_site_local_at(facebook.get("since"), site_zone)
        if since is None or website_at < since:
            return False
    return True


def facebook_message(config, show, meta, title, permalink, generate_fn, now):
    """
    The post's text: the LinkedIn post's words when it has them, otherwise written the same way. Wording that says "Today"
    is not reused on a later day.
    """
    episode_date = meta.get("ng_episode_date", "")
    same_day = episode_date == now.astimezone(show_zone(show, "script_timezone")).date().isoformat()
    wording = meta.get("ng_linkedin_text") or ""
    if not wording or (not same_day and wording.startswith(linkedin_copy.OPENING_PREFIX)):
        wording = newscast_updates.plain_from_commentary(
            linkedin_text(config, show, meta, title, linkedin_post.tag_link(permalink), generate_fn, now, network="Facebook"))
    sponsor = ((show.get("linkedin") or {}).get("sponsor") or {}).get("name")
    message = facebook_post.message_from_wording(wording, permalink, sponsor)
    return facebook_post.add_sponsor_address(message, sponsor, (show.get("facebook") or {}).get("sponsor_url"))


def _fail_facebook_post(wp, config, show, episode_id, message, pending):
    wp.update_step(episode_id, "facebook_posted", "failed", note=message[:500])
    for action in pending:
        wp.update_action(show["id"], action["id"], "failed")
    notify_failure(config, show["name"], "facebook_posted", message)


def _record_facebook_post(wp, show, episode_id, post_id, pending, adopted):
    note = f"Already on Facebook ({post_id})." if adopted else f"Posted to Facebook ({post_id})."
    wp.update_step(episode_id, "facebook_posted", "done", note=note)
    try:
        wp.update_episode_meta(episode_id, {"ng_facebook_post_id": post_id, "ng_facebook_attempt": ""})
    except Exception:
        logger.warning("Could not record Facebook post %s on episode %s; the step is done and the Page search prevents a repeat.", post_id, episode_id, exc_info=True)
    for action in pending:
        wp.update_action(show["id"], action["id"], "done")
    logger.info("Facebook post for episode %s (%s): %s", episode_id, show["name"], note)


def _facebook_status_message(exc):
    """What a Facebook error means for the person reading the dashboard."""
    if exc.code == 190:
        return "Facebook rejected the saved connection (it expired or was revoked). Connect again with facebook_tools.py, then use Post to Facebook on the episode screen. " + str(exc)
    if exc.code in (10, 200):
        return "Facebook refused the post: the connection needs permission to publish to this Page. Connect again with facebook_tools.py. " + str(exc)
    return str(exc)


def post_episode_to_facebook(wp, facebook_record, config, show, episode, pending, now=None, generate_fn=None):
    """Posts the episode to the show's Facebook Page, once. Never raises. Safe to run again after any failure, crash or manual re-run."""
    episode_id = episode["id"]
    now = now or datetime.now(timezone.utc)
    try:
        page_id = (show.get("facebook") or {}).get("page_id")
        if not page_id:
            _fail_facebook_post(wp, config, show, episode_id, "Facebook posting is on, but the show has no Facebook Page set on its setup screen.", pending)
            return
        page = (facebook_record or {}).get("pages", {}).get(str(page_id))
        if not page:
            _fail_facebook_post(wp, config, show, episode_id, f"Facebook posting is on, but the server has no connection for Page {page_id}. Run facebook_tools.py connect, then use Post to Facebook on the episode screen.", pending)
            return
        client = FacebookClient(page["access_token"])

        step_status = episode.get("step_status") or {}
        website_at = _parse_site_local_at(step_status.get("website_published", {}).get("at"), show_zone(show, "site_timezone"))
        if not pending and website_at is not None and now - website_at > FACEBOOK_STALE_AFTER:
            hours = int((now - website_at).total_seconds() // 3600)
            _fail_facebook_post(wp, config, show, episode_id,
                                f"Not posted: the episode went live {hours} hours ago, too late for a daily post. Use Post to Facebook on the episode screen to post it anyway.", pending)
            return

        full = wp.get_episode(episode_id)
        meta = full.get("meta", {})
        permalink = meta.get("ng_url_website") or ""
        if meta.get("ng_facebook_post_id"):
            _record_facebook_post(wp, show, episode_id, meta["ng_facebook_post_id"], pending, adopted=True)
            return
        if not permalink:
            raise facebook_post.FacebookPostError("The episode has no website page address to link to.")

        try:
            existing = client.find_post(page_id, lambda post: facebook_post.post_mentions_episode(post, permalink))
        except FacebookError as exc:
            if meta.get("ng_facebook_attempt"):
                # An earlier try may have posted and the Page cannot be searched now: posting again could double it.
                _fail_facebook_post(wp, config, show, episode_id,
                                    f"An earlier attempt may already have posted this episode, and the Page's posts could not be read to check ({exc}). Look at the Page; if the post is there, nothing more is needed.", pending)
                return
            if exc.transient:
                raise
            logger.warning("Could not search the Facebook Page for an existing post (%s); no earlier attempt is recorded, so posting.", exc)
            existing = None
        if existing:
            _record_facebook_post(wp, show, episode_id, str(existing.get("id") or "(unknown id)"), pending, adopted=True)
            return

        title = meta.get("ng_meta_captivate_title") or full.get("title", {}).get("rendered", "")
        message = facebook_message(config, show, meta, title, permalink, generate_fn, now)

        wp.update_step(episode_id, "facebook_posted", "in_progress")
        wp.update_episode_meta(episode_id, {"ng_facebook_attempt": now.isoformat()})
        try:
            post_id = client.create_post(page_id, message, facebook_post.tag_link(permalink))
        except FacebookError as exc:
            if exc.status is not None and 400 <= exc.status < 500:
                if not exc.transient:
                    wp.update_episode_meta(episode_id, {"ng_facebook_attempt": ""})     # Facebook said no: nothing was created
                raise
            raise FacebookError(f"Facebook did not confirm the post ({exc}). Check the Page: if it is there, nothing more is needed; if not, use Post to Facebook on the episode screen (it checks for an existing post first).", status=exc.status, code=exc.code) from None
        _record_facebook_post(wp, show, episode_id, post_id, pending, adopted=False)
    except FacebookError as exc:
        ready = _linkedin_ready_at(show, episode)       # when the website page went live
        if exc.transient and now - (ready or now) < timedelta(minutes=FACEBOOK_RETRY_WINDOW_MINUTES):
            logger.warning("Facebook post for episode %s (%s) not made yet, will retry: %s", episode_id, show["name"], exc)
            try:
                wp.update_step(episode_id, "facebook_posted", "pending")
            except Exception:
                logger.warning("Could not reset the Facebook step for episode %s.", episode_id, exc_info=True)
            return
        logger.error("Facebook post failed for episode %s (%s): %s", episode_id, show["name"], exc)
        _fail_facebook_post(wp, config, show, episode_id, _facebook_status_message(exc), pending)
    except Exception as exc:
        logger.exception("Facebook post failed for episode %s (%s)", episode_id, show["name"])
        _fail_facebook_post(wp, config, show, episode_id, str(exc), pending)


def warn_facebook_connection(config, facebook_record, page_id, memory=alert_memory, now=None):
    """Tells the operator, once a day, that the show's Facebook connection is missing or its data access is about to run out."""
    now = now if now is not None else time.time()
    page = (facebook_record or {}).get("pages", {}).get(str(page_id or ""))
    if not page:
        problem = "Facebook posting is on, but the server has no connection for the show's Page. Run facebook_tools.py connect."
    else:
        ends = [stamp for stamp in (page.get("expires_at"), page.get("data_access_expires_at")) if stamp]
        if not ends or min(ends) - now > linkedin_token.WARN_DAYS * 86400:
            return
        when = datetime.fromtimestamp(min(ends), timezone.utc).strftime("%Y-%m-%d")
        problem = f"The Facebook connection's access runs out on {when}, and posting may stop then. Run facebook_tools.py connect again with a new token."
    key = f"facebook-connection:{datetime.fromtimestamp(now, timezone.utc).strftime('%Y-%m-%d')}"
    if memory.already_sent(key):
        return
    if send_notice(config, "Net Gain Studio: Facebook connection needs attention", problem):
        try:
            memory.mark_sent(key)
        except OSError:
            logger.warning("Could not record the Facebook connection alert as sent.", exc_info=True)


def process_facebook_posts(wp, config, show, generate_fn=None, record=None):
    """Returns True if any episode was worked on."""
    facebook = show.get("facebook") or {}
    if not facebook.get("enabled"):
        return False
    record = record if record is not None else facebook_token.load_token()
    warn_facebook_connection(config, record, facebook.get("page_id"))
    acted = False
    for episode in show.get("in_flight_episodes", []) or []:
        if not facebook_post_due(show, episode):
            continue
        acted = True
        post_episode_to_facebook(wp, record, config, show, episode, _facebook_pending_actions(show, episode), generate_fn=generate_fn)
    return acted


def process_show(wp, client, captivate, vertex_client, config, show, kit_client=None, linkedin_client=None):
    """
    One pass over one show, in the order a finished recording travels: a replaced file settles first, then images,
    Captivate, the website (and the signature strip), YouTube, then the email through Kit and the LinkedIn post (each depends on none of the earlier steps except the website page); the housekeeping that can take minutes (tagging photos)
    and script generation come last so they never hold up a release. Called every minute by cron under the show's lock.
    """
    set_retired_tickers(show.get("retired_tickers"))    # for everything written in this pass; each show has its own list
    run_phase(
        wp, show, "audio replacements", process_audio_replacements, wp, captivate, config, show, notify_failure,
        refresh=bool(show.get("audio_replacements")),
    )
    run_phase(wp, show, "finalizations", check_finalizations, wp, show)
    run_phase(wp, show, "editor changes", process_pending_updates, wp, client, captivate, linkedin_client, config, show)
    run_phase(wp, show, "image rendering", process_image_rendering, wp, client, vertex_client, config, show)
    run_phase(wp, show, "Captivate publishes", process_captivate_publishes, wp, client, captivate, config, show)
    run_phase(wp, show, "Captivate live check", process_captivate_live_check, wp, captivate, config, show)
    run_phase(wp, show, "website publishes", process_website_publishes, wp, client, config, show, captivate)
    run_phase(wp, show, "publish watchdog", process_publish_watchdog, config, show)
    run_phase(wp, show, "YouTube publishes", process_youtube_publishes, wp, client, config, show)
    run_phase(wp, show, "Kit emails", process_kit_emails, wp, kit_client, config, show)
    run_phase(wp, show, "Kit weekly roundup", process_kit_weekly, wp, kit_client, config, show)
    run_phase(wp, show, "LinkedIn posts", process_linkedin_posts, wp, linkedin_client, config, show,
              lambda **kwargs: anthropic_generate(client, **kwargs))
    run_phase(wp, show, "Facebook posts", process_facebook_posts, wp, config, show,
              lambda **kwargs: anthropic_generate(client, **kwargs))
    run_phase(wp, show, "YouTube clips", process_story_clips, wp, client, config, show)
    run_phase(wp, show, "index refresh", process_index_refresh, wp, config, show)
    run_phase(wp, show, "script generation", process_script_generation, wp, client, config, show)
    if housekeeping_due():
        run_phase(wp, show, "photo tagging", process_photo_tagging, wp, client, config, show)
        run_phase(wp, show, "photo digest", process_photo_digest, wp, config, show)


def process_story_clips(wp, client, config, show):
    """
    One per-story YouTube clip per pass (youtube_clips.py), for the episode the upload left a note about. Waits until the
    daily email and the LinkedIn post have been settled (they depend on nothing here and must never wait on it), makes one
    clip, and stops. A failed pass is counted; the third drops the note and tells the operator once. Does nothing, and asks
    the site for nothing, unless the show is switched on and an episode is waiting.
    """
    if show["id"] not in (config.get("YOUTUBE_CLIPS_SHOWS") or ()):
        return
    entry = youtube_clips.queued_for(show["id"])
    if not entry:
        return
    episode_id = entry["episode_id"]
    meta = wp.get_episode(episode_id).get("meta", {})
    steps = meta.get("ng_step_status") or {}
    for step, setting in (("kit_emailed", "kit"), ("linkedin_posted", "linkedin")):
        if (show.get(setting) or {}).get("enabled") and (steps.get(step) or {}).get("status", "pending") in ("pending", "in_progress", "queued"):
            return
    try:
        chapters = json.loads(meta.get("ng_chapters") or "[]")
    except ValueError:
        chapters = []
    paragraphs = entities_news_paragraphs(meta.get("ng_script_final", ""), show["name"])
    made = youtube_clips.stored_clips(meta)
    done = {c["story"] for c in made}
    pending = [p for p in youtube_clips.plan_clips(chapters, paragraphs) if p["story"] not in done] if chapters else []
    audio_file = youtube_clips.AUDIO_DIR / f"episode-{episode_id}.audio"
    if not pending:
        youtube_clips.drop(show["id"])
        audio_file.unlink(missing_ok=True)
        return
    item = pending[0]
    try:
        if not audio_file.exists():
            audio_file.parent.mkdir(parents=True, exist_ok=True)
            audio_file.write_bytes(wp.download_binary(wp.get_attachment_url(meta["ng_audio_attachment_id"])))
        copy = youtube_clips.generate_clip_copy(
            lambda **kwargs: anthropic_generate(client, **kwargs), show["name"], item["name"], item["text"],
            avoid_titles=[meta.get("ng_meta_youtube_title", "")],
        )
        clip_audio = youtube_clips.cut_audio(str(audio_file), item["start"], item["end"], ffmpeg_path())
        thumbnail_bytes = wp.download_binary(wp.get_attachment_url(meta["ng_image_16x9_id"]))
        service = yt.build_service(wp.get_youtube_access_token(show["id"])["access_token"])
        if yt.get_own_channel_id(service) != show.get("youtube_channel_id"):
            raise RuntimeError("The YouTube connection's channel does not match this show's stored channel; refusing to upload.")
        description = youtube_clips.clip_description(
            copy["hook"], yt.watch_url(entry["video_id"]), meta.get("ng_url_website", ""),
            show.get("youtube_description_boilerplate", ""), show.get("youtube_hashtags") or [],
        )
        snippet = {
            "title": copy["title"], "description": description, "tags": copy["tags"], "categoryId": "25",
            "defaultLanguage": "en", "defaultAudioLanguage": "en",
        }
        with tempfile.TemporaryDirectory() as workdir:
            video_path, _duration = render_still_video(thumbnail_bytes, clip_audio, workdir, audio_extension="mp3")
            video_id = yt.upload_video(service, video_path, snippet, build_youtube_upload_status(show))
            # Saved at once: it is what stops a retry from making the same clip twice.
            made.append({"story": item["story"], "video_id": video_id,
                         "title": copy["title"], "description": description, "tags": copy["tags"]})
            wp.update_episode_meta(episode_id, {"ng_youtube_clips": json.dumps(made)})
            thumbnail_path = Path(workdir) / "thumbnail.jpg"
            thumbnail_path.write_bytes(thumbnail_bytes)
            try:
                yt.set_thumbnail(service, video_id, str(thumbnail_path))
            except Exception as exc:
                logger.warning("Could not set the thumbnail on clip %s: %s", video_id, exc)
        youtube_clips.clear_failures(show["id"])
        logger.info("Made YouTube clip %s for story %d of episode %s (%s).", video_id, item["story"], episode_id, show["name"])
    except Exception as exc:
        failures = youtube_clips.note_failure(show["id"])
        logger.warning("YouTube clip for story %d of episode %s failed (%d of %d): %s", item["story"], episode_id, failures, youtube_clips.MAX_FAILURES, exc)
        if failures >= youtube_clips.MAX_FAILURES:
            notify_failure(config, show["name"], "youtube_clips", f"Giving up on the YouTube clips for episode {episode_id} after {failures} failed passes: {exc}")


def process_pending_updates(wp, client, captivate, linkedin_client, config, show):
    """
    Changes made on the Newscast screen, sent on to Captivate, YouTube, its clips and LinkedIn: only the changed fields, one
    report per destination. A destination that keeps failing is given up after a few passes and the operator told once; a
    fresh save queues it again.
    """
    for item in show.get("pending_updates") or []:
        episode_id = item["id"]
        meta = wp.get_episode(episode_id).get("meta", {})
        for destination, entry in (item.get("pushes") or {}).items():
            fields = entry.get("fields") or []
            try:
                _push_update(wp, client, captivate, linkedin_client, config, show, episode_id, meta, destination, fields)
                wp.report_update(episode_id, destination, entry.get("seq"), True)
                logger.info("Sent the %s changes of episode %s to %s.", ", ".join(map(str, fields)), episode_id, destination)
            except Exception as exc:
                logger.warning("Could not send episode %s changes to %s: %s", episode_id, destination, exc, exc_info=True)
                wp.report_update(episode_id, destination, entry.get("seq"), False, str(exc)[:300])
                if int(entry.get("attempts") or 0) == UPDATE_ATTEMPTS - 1:
                    notify_failure(config, show["name"], f"sending your edit to {destination}",
                                   f"The change to the newscast of {item.get('episode_date', '')} could not be sent: {exc}")


UPDATE_ATTEMPTS = 5      # the same number the plugin stops listing a change at


def _push_update(wp, client, captivate, linkedin_client, config, show, episode_id, meta, destination, fields):
    if destination == "captivate":
        art = wp.get_attachment_url(meta["ng_image_square_id"], original=True) if "picture" in fields and meta.get("ng_image_square_id") else ""
        notes = append_notes_footer(meta.get("ng_meta_captivate_notes", ""), show.get("captivate_notes_footer"))
        newscast_updates.update_captivate(captivate, show, meta, fields, notes, art)
    elif destination == "youtube":
        video_id = meta.get("ng_youtube_video_id")
        if not video_id:
            raise RuntimeError("The episode has no YouTube video.")
        description = meta.get("ng_youtube_description_live") or ""
        if "description" in fields and not description:
            description = build_final_youtube_description(
                meta.get("ng_meta_youtube_description", ""), meta.get("ng_url_website", ""),
                show.get("youtube_description_boilerplate", ""), youtube_hashtags_for(show, meta),
                youtube_chapters_block(wp, config, show, episode_id, meta),
            )
        service = newscast_updates.youtube_service(wp, show)
        with tempfile.TemporaryDirectory() as workdir:
            newscast_updates.update_youtube_video(
                service, video_id, newscast_updates.youtube_changes(meta, fields, description),
                _thumbnail_file(wp, meta, workdir) if "picture" in fields else None,
            )
    elif destination == "clips":
        service = newscast_updates.youtube_service(wp, show)
        with tempfile.TemporaryDirectory() as workdir:
            for video_id, (changes, picture) in newscast_updates.clip_changes(meta, fields).items():
                newscast_updates.update_youtube_video(
                    service, video_id, changes, _thumbnail_file(wp, meta, workdir) if picture else None)
    elif destination == "linkedin":
        if linkedin_client is None:
            raise RuntimeError("The server has no LinkedIn sign-in saved.")
        linkedin_client.update_commentary(
            meta["ng_linkedin_post_urn"],
            newscast_updates.commentary_from_plain(meta.get("ng_linkedin_text", ""), (show.get("linkedin") or {}).get("sponsor")),
        )
    else:
        raise RuntimeError(f"Unknown destination {destination!r}.")


def _thumbnail_file(wp, meta, workdir):
    path = Path(workdir) / "thumbnail.jpg"
    if not path.exists():
        path.write_bytes(wp.download_binary(wp.get_attachment_url(meta["ng_image_16x9_id"])))
    return path


# Cron starts a pass every minute so a finished recording is picked up quickly, but nothing about tagging uploaded photos
# needs that: it keeps the old five-minute rhythm, so an idle minute costs the site one request, not a photo-library read.
HOUSEKEEPING_EVERY_MINUTES = 5


def housekeeping_due(now=None):
    return (now or datetime.now()).minute % HOUSEKEEPING_EVERY_MINUTES == 0


def _hold_script(episode_id, draft, forced_ids):
    """Keeps a freshly written draft before anything is sent to the site. False if it could not be kept."""
    try:
        script_hold.hold(episode_id, draft, forced_ids)
        return True
    except OSError:
        logger.warning("Could not keep a local copy of the script for episode %s.", episode_id, exc_info=True)
        return False


def _alert_script_not_recorded(config, show_name, episode_id, exc):
    """One email per episode: the script is safe, but the site does not show it yet."""
    key = f"script-not-recorded:{episode_id}"
    if alert_memory.already_sent(key):
        return
    notify_failure(
        config, show_name, "script_generated",
        "The script is written but the site has not recorded it yet. A later pass records it; no second script is "
        f"written. Last error: {exc}",
    )
    try:
        alert_memory.mark_sent(key)
    except OSError:
        logger.warning("Could not remember the alert for episode %s.", episode_id, exc_info=True)


def process_script_generation(wp, client, config, show):
    # Read in the show's script-generation zone: the zone the target time, the recording days and the episode date are all
    # anchored to (the plugin's "Script generation time" setting).
    now_local = datetime.now(show_zone(show, "script_timezone"))
    today_str = now_local.date().isoformat()

    episode_date, pending_actions = script_generation_due(show, today_str, now_local)
    if episode_date is None:
        return

    episode = wp.find_or_create_episode(
        show["id"], episode_date, show["name"], show.get("effective_talent_today") or 0
    )
    step_status = episode.get("meta", {}).get("ng_step_status", {}) or {}
    current_status = step_status.get("script_generated", {}).get("status", "pending")

    # A pending action's force=True (set only by an explicit "Regenerate" click on
    # an already-completed step, Section 8.2) is the one thing allowed to bypass
    # the ordinary idempotent skip - see Phase 4's plan for why this is needed.
    forced_ids = [action["id"] for action in pending_actions if action.get("force")]
    forced = bool(forced_ids)

    if current_status in ("done", "degraded") and not forced:
        for action in pending_actions:
            wp.update_action(show["id"], action["id"], "done")
        script_hold.release(episode["id"])
        logger.info("Script already generated for %s on %s - skipping.", show["name"], episode_date)
        return

    # A script an earlier pass wrote but could not record on the site is recorded now, never written again.
    draft = script_hold.held(episode["id"], forced_ids)
    written = draft is not None

    if not written:
        wp.update_step(episode["id"], "script_generated", "in_progress")

    try:
        if written:
            logger.info("The script for %s (%s) is already written; recording it on the site.", show["name"], episode_date)
        else:
            show_details = wp.get_show(show["id"])
            show_meta = show_details.get("meta", {})
            show_for_generation = dict(
                show,
                guidelines_page_id=show_meta.get("ng_guidelines_page_id", 0),
                guidelines_html=show_details.get("ng_guidelines_html", ""),
                index_snapshot=show_meta.get("ng_index_snapshot") or {},
                index_last_refresh_date=show_meta.get("ng_index_last_refresh_date", ""),
            )

            recent_episodes = wp.list_episodes_for_show(show["id"])
            draft = generate_script_for_show(
                lambda **kwargs: anthropic_generate(client, **kwargs),
                show_for_generation,
                episode_date,
                recent_episodes,
            )
            written = _hold_script(episode["id"], draft, forced_ids)
        wp.update_episode_meta(episode["id"], {"ng_script_draft": draft})
        word_count = len(draft.split())
        if word_count < MIN_SCRIPT_WORDS:
            # A live incident (2026-09-10) produced non-empty text that wasn't a
            # script at all - Claude explaining it had exhausted its web-search
            # budget and asking to be re-prompted. That's now fixed at the
            # source (anthropic_client.py), but this is a cheap, general
            # backstop against the *shape* of that failure recurring in some
            # other form: no real spoken newscast segment is this short,
            # regardless of show, so flag rather than silently trust it.
            wp.update_step(
                episode["id"],
                "script_generated",
                "degraded",
                note=f"Draft is only {word_count} words - suspiciously short for a real script.",
            )
            logger.warning(
                "Script for %s (%s) is only %d words - flagged degraded, not done.",
                show["name"], episode_date, word_count,
            )
        else:
            wp.update_step(episode["id"], "script_generated", "done")
            logger.info("Generated script for %s (%s).", show["name"], episode_date)
        for action in pending_actions:
            wp.update_action(show["id"], action["id"], "done")
        script_hold.release(episode["id"])
    except Exception as exc:
        if written:
            # Nothing is marked failed and any request stays pending, so the next pass records the script.
            logger.exception("The script for %s (%s) is written but not recorded yet.", show["name"], episode_date)
            _alert_script_not_recorded(config, show["name"], episode["id"], exc)
            return
        logger.exception("Script generation failed for %s (%s)", show["name"], episode_date)
        wp.update_step(episode["id"], "script_generated", "failed", note=str(exc)[:500])
        for action in pending_actions:
            wp.update_action(show["id"], action["id"], "failed")
        notify_failure(config, show["name"], "script_generated", str(exc))


def get_tick_context_once(wp):
    """
    Asks the site what is due, from one pass at a time. Returns the shows, or None when this pass should step aside:
    another pass is already asking, or the site failed to answer a moment ago. Cron starts a pass every minute and this
    request can retry for minutes, so without this a slow site collects a pile of passes all repeating it. A failure is
    still raised (after being remembered), exactly as before.
    """
    waiting = fetch_backoff_remaining()
    if waiting > 0:
        logger.info("The site did not answer the last time it was asked; waiting %.0f more seconds before asking again.", waiting)
        return None
    try:
        with fetch_lock():
            try:
                shows = wp.get_tick_context()
            except Exception:
                note_fetch_failed()
                raise
            clear_fetch_failure()
            return shows
    except FetchBusy:
        logger.info("An earlier pass is still asking the site what is due; skipping this one.")
        return None


def main():
    try:
        config = load_config()
    except ConfigError as exc:
        logger.error(str(exc))
        sys.exit(1)

    wp = WPClient(config["WP_BASE_URL"], config["WP_SERVICE_USERNAME"], config["WP_SERVICE_APP_PASSWORD"])
    # Explicit bound, not left to the SDK's own default - live incident
    # (2026-09-11) caught a request truly stalled in a raw socket read with no
    # data arriving, for 20+ minutes with no error and no way to tell it apart
    # from a legitimate long search-heavy call from the outside. 600s is
    # generous enough to not cut off a real call (the longest observed
    # successful single call ran ~7 minutes) while still being a real bound
    # rather than an indefinite hang.
    client = anthropic.Anthropic(api_key=config["ANTHROPIC_API_KEY"], timeout=600.0)
    captivate = CaptivateClient(config["CAPTIVATE_USER_ID"], config["CAPTIVATE_API_TOKEN"])
    vertex_client = build_vertex_client(config)
    kit_client = KitClient(config["KIT_API_KEY"]) if config.get("KIT_API_KEY") else None
    linkedin_client = build_linkedin_client(config)

    shows = get_tick_context_once(wp)
    if shows is None:
        return
    logger.info("Tick: %d active show(s).", len(shows))

    for show in shows:
        try:
            # Cron starts a pass every minute; a pass still working on this show (a long script, a slow publish) makes
            # this one step aside rather than race it. Shows lock separately, so one show's slow work never holds up
            # another's.
            with show_lock(show["id"]):
                process_show(wp, client, captivate, vertex_client, config, show, kit_client, linkedin_client)
        except ShowBusy as busy:
            note_busy_show(config, show, busy)
        except Exception:
            # A failure in due-checking/episode lookup itself (before we even reach
            # process_show's own try/except) must still not stop the other shows.
            logger.exception("Unhandled error processing show %s", show.get("name", show.get("id")))

    try:
        site_cache.purge_if_changed(shows)
    except Exception:
        logger.exception("Could not clear the page copies")


# A pass that has held a show's lock this long is stuck, not working: nothing in a normal pass runs anywhere near it
# (the longest, script generation, is bounded by the 10-minute request timeout).
STUCK_PASS_MINUTES = 45


def note_busy_show(config, show, busy):
    """Logs a skipped pass, and tells the operator once if the pass holding the lock has clearly hung."""
    held = busy.held_seconds
    logger.info("Show %s is still being processed by an earlier pass (%s); skipping this one.", show.get("name", show["id"]),
                f"{held / 60:.0f} min" if held is not None else "age unknown")
    if held is not None and STUCK_PASS_MINUTES * 60 <= held < (STUCK_PASS_MINUTES + 1) * 60:
        notify_failure(config, show.get("name", str(show["id"])), "background job",
                       f"A pass has been running for over {STUCK_PASS_MINUTES} minutes and is blocking every later pass for this show.")


if __name__ == "__main__":
    main()
