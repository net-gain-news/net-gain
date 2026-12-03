"""
Where each story starts in an episode's audio, for YouTube chapters (and the per-story clips built on them).

The script says what is spoken; the audio says when. Google's Speech-to-Text gives every spoken word a start time, and the
script's first words of each story are found in that stream. A chapter is only ever produced when the match is clearly
right (see build_chapters): a wrong timestamp on a public video is worse than none, so every doubt means "no chapters".

Cloud Speech-to-Text must be switched on for the project (GOOGLE_CLOUD_PROJECT). Audio is cut into pieces of under a
minute at the quiet gaps between sentences (the plain recognize call takes at most a minute), each piece transcribed, and
the words put back on the episode's own clock. The only heavy work is two ffmpeg passes; nothing runs on the host that
can strain it.
"""
import base64
import json
import logging
import re
import subprocess

import requests

logger = logging.getLogger("net_gain.audio_alignment")

SPEECH_URL = "https://speech.googleapis.com/v1/speech:recognize"
CHUNK_MAX_SECONDS = 55.0
CHUNK_MIN_SECONDS = 20.0
SILENCE_NOISE_DB = -38
SILENCE_MIN_SECONDS = 0.35

MATCH_WORDS = 10           # how many opening words of a paragraph are looked for
MATCH_MIN_FRACTION = 0.6   # of the opening words that must be found for a start to count
MIN_CHAPTER_SECONDS = 10.0 # YouTube's own minimum
MAX_DRIFT_FRACTION = 0.25  # a found start may differ from the word-count estimate by this much of the episode
LEAD_IN_SECONDS = 0.5      # a chapter begins just before the first word, not on it
TAIL_OUT_SECONDS = 0.3     # a story's audio ends this long before the next paragraph's first word (inside the pause)


class AlignmentError(RuntimeError):
    """The timing could not be worked out, or not reliably. Callers carry on without chapters."""


class SpeechApiDisabled(AlignmentError):
    """Cloud Speech-to-Text is not switched on for the project."""


# --- cutting the audio ------------------------------------------------------------------------------------------------

def parse_silences(ffmpeg_stderr):
    """[(start, end)] from ffmpeg's silencedetect log."""
    found = re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", ffmpeg_stderr or "")
    return [(float(end) - float(length), float(end)) for end, length in found]


def parse_duration(ffmpeg_stderr):
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ffmpeg_stderr or "")
    if not match:
        raise AlignmentError("Could not read the audio's length.")
    return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))


def plan_chunks(duration, silences, max_seconds=CHUNK_MAX_SECONDS, min_seconds=CHUNK_MIN_SECONDS):
    """
    [(start, end)] covering the whole audio in pieces of at most max_seconds, each cut in the middle of a quiet gap so no
    word is split. A piece is cut at the latest gap that keeps it under the limit; with no gap in reach it is cut at the
    limit itself (a word may then be split, which only costs that one word).
    """
    cuts, start = [], 0.0
    gaps = sorted((a + b) / 2 for a, b in silences)
    while duration - start > max_seconds:
        reachable = [g for g in gaps if start + min_seconds <= g <= start + max_seconds]
        end = reachable[-1] if reachable else start + max_seconds
        cuts.append((start, end))
        start = end
    cuts.append((start, duration))
    return cuts


def analyse_audio(audio_path, ffmpeg_bin, run=subprocess.run):
    """(duration, silences) of an audio file, from one ffmpeg pass."""
    result = run(
        [ffmpeg_bin, "-i", audio_path, "-af", f"silencedetect=noise={SILENCE_NOISE_DB}dB:d={SILENCE_MIN_SECONDS}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    return parse_duration(result.stderr), parse_silences(result.stderr)


def flac_piece(audio_path, start, end, ffmpeg_bin, run=subprocess.run):
    """One piece of the audio as 16 kHz mono FLAC bytes."""
    result = run(
        [ffmpeg_bin, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", audio_path,
         "-ac", "1", "-ar", "16000", "-f", "flac", "pipe:1"],
        capture_output=True,
    )
    if result.returncode != 0 or not result.stdout:
        raise AlignmentError("ffmpeg could not cut a piece of the audio.")
    return result.stdout


# --- the speech service ---------------------------------------------------------------------------------------------

def _seconds(value):
    try:
        return float(str(value).rstrip("s"))
    except (TypeError, ValueError):
        return 0.0


def parse_words(response_json, offset):
    """[{"w": word, "s": start, "e": end}] on the episode's clock, from one recognize response."""
    words = []
    for result in (response_json or {}).get("results") or []:
        alternatives = result.get("alternatives") or []
        for item in (alternatives[0].get("words") if alternatives else None) or []:
            words.append({"w": str(item.get("word", "")), "s": offset + _seconds(item.get("startTime")), "e": offset + _seconds(item.get("endTime"))})
    return words


def recognize(token, flac_bytes, post=requests.post):
    body = {
        "config": {"encoding": "FLAC", "sampleRateHertz": 16000, "languageCode": "en-US", "enableWordTimeOffsets": True, "model": "latest_long"},
        "audio": {"content": base64.b64encode(flac_bytes).decode()},
    }
    response = post(SPEECH_URL, headers={"Authorization": "Bearer " + token}, json=body, timeout=180)
    if response.status_code == 403 and "SERVICE_DISABLED" in response.text:
        raise SpeechApiDisabled("Cloud Speech-to-Text is not switched on for this Google Cloud project.")
    if response.status_code != 200:
        raise AlignmentError(f"Speech-to-Text answered {response.status_code}: {response.text[:200]}")
    return response.json()


def access_token(service_account_json):
    from google.oauth2 import service_account
    import google.auth.transport.requests as transport

    credentials = service_account.Credentials.from_service_account_info(
        json.loads(service_account_json), scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    credentials.refresh(transport.Request())
    return credentials.token


def transcribe(audio_path, service_account_json, ffmpeg_bin, recognize_fn=recognize, token_fn=access_token):
    """(words, duration): every spoken word with its start and end second."""
    duration, silences = analyse_audio(audio_path, ffmpeg_bin)
    token = token_fn(service_account_json)
    words = []
    for start, end in plan_chunks(duration, silences):
        response = recognize_fn(token, flac_piece(audio_path, start, end, ffmpeg_bin))
        words.extend(parse_words(response, start))
    if not words:
        raise AlignmentError("No words were recognised in the audio.")
    return words, duration


# --- finding the stories ----------------------------------------------------------------------------------------------

def normalise(word):
    return re.sub(r"[^a-z0-9]", "", str(word or "").lower().replace("‑", ""))


def _tokens(text):
    return [t for t in (normalise(w) for w in str(text or "").split()) if t]


def _match_score(spoken, index, opening):
    """
    How well the spoken words from `index` follow the paragraph's opening words, in order: each opening word counts when it is
    spoken at its own place or one place either side (the speech service drops or adds a word now and then, and writes "fifteen
    hundred" as "1500"). Position matters: a window that merely contains the same words, because the previous paragraph ended on
    one of them, scores low - that tie is what once put a start two seconds early.
    """
    hits = 0
    for k, token in enumerate(opening):
        near = spoken[max(0, index + k - 1):index + k + 2]
        if token in near:
            hits += 1
    return hits


def locate(words, paragraphs, duration, spoken_word_count=None):
    """
    [(start_second, matched_fraction)] for each paragraph: where its opening words are found in the spoken stream. Starts
    must run forward in order. A number the speech service wrote as digits is not counted for or against a paragraph (the
    script spells it out), so a paragraph is judged on its words only. A paragraph that cannot be found raises.
    """
    spoken = [normalise(w["w"]) for w in words]
    total_words = spoken_word_count or sum(len(_tokens(p)) for p in paragraphs) or 1
    found, floor, consumed = [], 0, 0
    for paragraph in paragraphs:
        opening = [t for t in _tokens(paragraph)[:MATCH_WORDS] if not t.isdigit()]
        if not opening:
            raise AlignmentError("A paragraph has no words to look for.")
        candidates = [(_match_score(spoken, index, opening), index) for index in range(floor, len(spoken))]
        needed = MATCH_MIN_FRACTION * len(opening)
        # A start that begins on the paragraph's own first word and matches well beats a slightly higher score from a later word
        # (the speech service sometimes adds a word, which shifts everything after it by one and flatters the next word).
        # Among equals, the earliest.
        starts = [(score, index) for score, index in candidates if spoken[index] == opening[0] and score >= needed]
        pool = starts or candidates
        best_score = max((score for score, _ in pool), default=-1)
        best_index = next((index for score, index in pool if score == best_score), None)
        fraction = best_score / len(opening) if best_index is not None else 0.0
        if best_index is None or fraction < MATCH_MIN_FRACTION:
            raise AlignmentError(f"Could not find the start of a paragraph in the audio (best match {fraction:.0%}).")
        start = words[best_index]["s"]
        expected = duration * consumed / total_words
        if abs(start - expected) > MAX_DRIFT_FRACTION * duration:
            raise AlignmentError(f"A paragraph starts at {start:.0f}s, far from where its length says it should ({expected:.0f}s).")
        found.append((start, fraction))
        floor = best_index + 1
        consumed += len(_tokens(paragraph))
    return found


_SMALL_WORDS = frozenset(
    "a an and as at but by for in of on or per the to up via vs".split()
)


def chapter_title(name):
    """
    A story's chapter title in one style, whatever case its caption was written in: each word capitalised except the small
    joining words (never the first), and any word that already has a capital after its first letter (AI, ISD, iPad), a
    digit or a symbol is left alone.
    """
    def fix(word, first):
        if not word or any(c.isupper() for c in word[1:]) or not word[0].isalpha():
            return word
        if not first and word.lower() in _SMALL_WORDS:
            return word.lower()
        return word[0].upper() + word[1:]

    words = re.sub(r"\s+", " ", str(name or "")).strip().split(" ")
    return " ".join("-".join(fix(part, i == 0 and j == 0) for j, part in enumerate(word.split("-"))) for i, word in enumerate(words)).strip()


def build_chapters(paragraphs, names, words, duration, spoken_word_count=None, tail=None, intro_title="Today's headlines"):
    """
    [(start, title, end)] in seconds for YouTube and the clips: the opening at 0:00, then each news story where it starts
    and where it ends (just before the next paragraph's first word). `paragraphs` are the script's news paragraphs, the
    opening first and then one per story; `names` are the stories' names in order; `spoken_word_count` is the length of
    the whole spoken script; `tail` is the paragraph that follows the last story (the market recap), which marks where
    the last story ends - without it the last story runs to the end of the audio. Raises AlignmentError unless every
    story is found and the result obeys YouTube's chapter rules.
    """
    if len(paragraphs) != len(names) + 1:
        raise AlignmentError(f"The script has {len(paragraphs) - 1} news stories but {len(names)} story names.")
    found = locate(words, list(paragraphs) + ([tail] if tail else []), duration, spoken_word_count)
    word_starts = [t for t, _ in found]
    titles = [intro_title] + [chapter_title(n) for n in names]
    chapters = []
    for i in range(len(paragraphs)):
        start = 0.0 if i == 0 else max(0.0, word_starts[i] - LEAD_IN_SECONDS)
        end = max(0.0, word_starts[i + 1] - TAIL_OUT_SECONDS) if i + 1 < len(word_starts) else duration
        chapters.append((start, titles[i], end))
    if len(chapters) < 3:
        raise AlignmentError("Fewer than three chapters.")
    for (a, _, _), (b, _, _) in zip(chapters, chapters[1:]):
        if b - a < MIN_CHAPTER_SECONDS:
            raise AlignmentError(f"Two chapters are only {b - a:.0f} seconds apart; YouTube needs at least {MIN_CHAPTER_SECONDS:.0f}.")
    if duration - chapters[-1][0] < MIN_CHAPTER_SECONDS:
        raise AlignmentError("The last chapter would be under ten seconds.")
    return chapters


def format_timestamp(seconds):
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def chapters_text(chapters):
    """The description block YouTube turns into chapters: one 'm:ss Title' per line, the first at 0:00."""
    return "CHAPTERS\n" + "\n".join(f"{format_timestamp(chapter[0])} {chapter[1]}" for chapter in chapters)


# --- one episode, end to end ------------------------------------------------------------------------------------------

def story_names(meta):
    """The episode's story names in script order, a name repeated for two links to one story counted once."""
    names = []
    for link in meta.get("ng_story_links") or []:
        title = str((link or {}).get("title", "")).strip() if isinstance(link, dict) else ""
        if title and (not names or names[-1] != title):
            names.append(title)
    return names


def chapters_for_episode(wp, config, show_name, meta, ffmpeg_bin, transcribe_fn=transcribe):
    """[(start, title, end)] for an episode from its saved script and audio. Raises AlignmentError when they cannot be trusted."""
    import os
    import tempfile

    from entities import news_paragraphs, spoken_script

    script = meta.get("ng_script_final") or ""
    paragraphs = news_paragraphs(script, show_name)
    everything = [p.strip() for p in re.split(r"\n\s*\n", spoken_script(script)) if p.strip()]
    tail = everything[len(paragraphs)] if len(everything) > len(paragraphs) and everything[:len(paragraphs)] == paragraphs else None
    names = story_names(meta)
    audio_id = meta.get("ng_audio_attachment_id")
    if not script or not audio_id:
        raise AlignmentError("The episode has no saved script or no audio.")
    with tempfile.TemporaryDirectory() as workdir:
        path = os.path.join(workdir, "episode-audio")
        with open(path, "wb") as handle:
            handle.write(wp.download_binary(wp.get_attachment_url(audio_id)))
        words, duration = transcribe_fn(path, config["GOOGLE_SERVICE_ACCOUNT_JSON"], ffmpeg_bin)
    return build_chapters(paragraphs, names, words, duration, len(spoken_script(script).split()), tail)
