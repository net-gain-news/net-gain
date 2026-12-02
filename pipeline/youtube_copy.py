"""
The text of a YouTube episode: what the metadata model is held to, and how the description is put together.

Plan of 2026-12-01 (YouTube search brought 72% of the channel's views, so titles and descriptions are the lever):
- the title is about ONE story, entity first, short (metadata_generation: YOUTUBE_TITLE_MAX_CHARS);
- the description opens with a hook whose first sentence fits what shows before "Show more", puts the episode link
  right after it, lists the other stories ("ALSO TODAY"), then the show's own footer, then the hashtags;
- chapters, when the episode has measured ones (youtube_chapters.py), sit between the story list and the footer.

Everything here is pure text logic with no network, like youtube_checklist.py.
"""
import re

# These mirror metadata_generation's constants; kept here so this module stands alone (metadata_generation imports it).
TITLE_MAX_CHARS = 70
HOOK_MAX_CHARS = 140   # the text folds at about 125 on most screens; a sentence a little over loses only its last words there
TAG_MIN_COUNT = 6
TAG_MAX_COUNT = 12
ALSO_TODAY = "ALSO TODAY"
BULLET = "•"
MAX_HASHTAGS = 6

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_TIMESTAMP_LINE = re.compile(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}\b", re.MULTILINE)
_INDEX_WORD = re.compile(r"\bIndex\b")
_STRAY_TICKER = re.compile(r"[.!?]\s*\(\$[A-Z][A-Z.]{0,6}\)")


def split_description(text):
    """(hook, rest): the first paragraph, and everything after the first blank line ('' when there is none)."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return "", ""
    parts = re.split(r"\n\s*\n", text, maxsplit=1)
    return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")


_ALSO_TODAY_LINE = re.compile(r"^\s*also\s+today\s*:?\s*$", re.IGNORECASE)
_BULLET_START = re.compile(r"^\s*[-*\u2022\u00b7]\s*")


def tidy_description(text):
    """
    The model's description with the small formatting variations put right, so they are never a reason to throw good copy
    away: the list header written as 'Also today:' or 'ALSO TODAY:' becomes ALSO TODAY, and a bullet written with - or *
    becomes the bullet character. Only the part after the first blank line is touched.
    """
    hook, rest = split_description(text)
    if not rest:
        return hook
    lines = []
    for index, line in enumerate(rest.split("\n")):
        if _ALSO_TODAY_LINE.match(line):
            line = ALSO_TODAY
        elif lines and _BULLET_START.match(line):
            line = f"{BULLET} " + _BULLET_START.sub("", line, count=1).strip()
        lines.append(line.rstrip())
    return hook + "\n\n" + "\n".join(lines).strip()


def first_sentence(hook):
    return _SENTENCE_END.split((hook or "").strip(), maxsplit=1)[0].strip()


def youtube_copy_problems(metadata):
    """{field: [sentence, ...]} for the YouTube fields that break a rule above ({} when none)."""
    problems = {}

    def add(field, sentence):
        problems.setdefault(field, []).append(sentence)

    title = (metadata.get("youtube_title") or "").strip()
    if len(title) > TITLE_MAX_CHARS:
        add("youtube_title", f"is {len(title)} characters; it must be at most {TITLE_MAX_CHARS}")

    description = metadata.get("youtube_description") or ""
    hook, rest = split_description(description)
    if not hook:
        add("youtube_description", "is empty")
    else:
        sentence = first_sentence(hook)
        if len(sentence) > HOOK_MAX_CHARS:
            add("youtube_description", f"opens with a {len(sentence)}-character sentence; the first sentence must be at most {HOOK_MAX_CHARS}")
    if rest:
        lines = [line.strip() for line in rest.split("\n") if line.strip()]
        if lines[0] != ALSO_TODAY:
            add("youtube_description", f"has a second part that does not start with the line {ALSO_TODAY}")
        elif any(not line.startswith(BULLET + " ") for line in lines[1:]):
            add("youtube_description", f"has a line under {ALSO_TODAY} that is not a bullet written \"{BULLET} Name: what happened\"")
        elif len(lines) < 2:
            add("youtube_description", f"has {ALSO_TODAY} with no stories under it")
    if _STRAY_TICKER.search(description):
        add("youtube_description", "has a ticker symbol after a full stop instead of right after the company's name")
    if _INDEX_WORD.search(description):
        add("youtube_description", "mentions the Index; the market recap never belongs in a description")
    if re.search(r"https?://|www\.", description, re.IGNORECASE):
        add("youtube_description", "contains a link; the pipeline adds the episode link itself")
    if "#" in description:
        add("youtube_description", "contains a hashtag; the pipeline adds the hashtags itself")
    if _TIMESTAMP_LINE.search(description):
        add("youtube_description", "contains timestamps; the pipeline adds chapters itself")

    tags = [t for t in (metadata.get("youtube_tags") or []) if isinstance(t, str) and t.strip()]
    lowered = [t.strip().lower() for t in tags]
    if len(tags) > TAG_MAX_COUNT:
        add("youtube_tags", f"has {len(tags)} tags; at most {TAG_MAX_COUNT}")
    if len(set(lowered)) != len(lowered):
        add("youtube_tags", "repeats a tag")
    if any(t.startswith("#") for t in tags):
        add("youtube_tags", "has a tag starting with #")
    return problems


def youtube_copy_feedback(problems):
    lines = [f"{field} {sentence}" for field, sentences in problems.items() for sentence in sentences]
    return (
        "\n\nYOUR PREVIOUS ATTEMPT BROKE A YOUTUBE COPY RULE:\n- " + "\n- ".join(lines)
        + "\nRewrite ALL fields, fixing these and keeping everything else, including the story order, exactly as "
        "the rules require."
    )


def hashtag_line(words):
    """'#A #B #C' from bare words, no repeats (any case); '' when there are none."""
    seen, out = set(), []
    for word in words or ():
        word = re.sub(r"[^A-Za-z0-9_]", "", str(word or "").replace("‑", ""))[:30]
        if word and word.lower() not in seen:
            seen.add(word.lower())
            out.append("#" + word)
    return " ".join(out)


def assemble_description(ai_description, website_url, boilerplate, hashtags=(), chapters_text=""):
    """
    The text sent to YouTube. In order: the hook (the model's first paragraph), the episode link, the rest of what the
    model wrote (the ALSO TODAY list), the chapters when the episode has them, the show's footer, and the hashtags last
    (YouTube shows the first three above the video title). A description written the old way - one paragraph - works
    unchanged: it is all hook, and the link follows it.
    """
    hook, rest = split_description(ai_description)
    parts = [hook]
    website_url = (website_url or "").strip()
    if website_url:
        parts.append(f"Full show notes and transcript: {website_url}")
    if rest:
        parts.append(rest)
    chapters_text = (chapters_text or "").strip()
    if chapters_text:
        parts.append(chapters_text)
    boilerplate = (boilerplate or "").strip()
    if boilerplate:
        parts.append(boilerplate)
    tags = hashtag_line(hashtags)
    if tags:
        parts.append(tags)
    return "\n\n".join(p for p in parts if p)
