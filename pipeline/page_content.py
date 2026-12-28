"""
The newscast page's words as fields (2026-12-28): summary, one entry per story (heading, text, source links, original
reporting), the markets and "what to watch" paragraphs and the closing note. Stored on the episode as ng_page_content; the
website draws the page from it (net-gain-studio/includes/class-episode-content.php) and editors change it there.

The model only says which paragraph of the script is what. Every word of body text is copied from the script by code, so the
page cannot drift from what was recorded. The script the anchor saved is taken as what was said (operator, 2026-12-28).
The two things the model writes are a story's heading, where the link's caption is not itself a headline (a forum thread's
title, say) or there is no link, and the sentence that states Net Gain's own reporting - and that one is only used when the
model can quote the words of the script that show it.
"""

import json
import logging
import re

from metadata_generation import script_links
from text_rules import K12_PROMPT_RULE

logger = logging.getLogger("net_gain.page_content")

LEAD = "Original reporting by Net Gain News."
MAX_ATTEMPTS = 3

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "greeting": {"type": "integer"},
        "stories": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "paragraphs": {"type": "array", "items": {"type": "integer"}},
                    "captions": {"type": "array", "items": {"type": "integer"}},
                    "caption_states_news": {"type": "boolean"},
                    "name": {"type": "string"},
                    "reporting_evidence": {"type": "string"},
                    "reporting_sentence": {"type": "string"},
                },
                "required": ["paragraphs", "captions", "caption_states_news", "name", "reporting_evidence", "reporting_sentence"],
                "additionalProperties": False,
            },
        },
        "markets": {"type": "array", "items": {"type": "integer"}},
        "markets_captions": {"type": "array", "items": {"type": "integer"}},
        "watch": {"type": "array", "items": {"type": "integer"}},
        "watch_captions": {"type": "array", "items": {"type": "integer"}},
        "signoff": {"type": "array", "items": {"type": "integer"}},
        "closing": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["greeting", "stories", "markets", "markets_captions", "watch", "watch_captions", "signoff", "closing"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = f"""You are given the numbered paragraphs of a recorded newscast script and its numbered link captions.
Say which paragraphs make up each part. Do not rewrite the script.

- greeting: the opening paragraph that greets the listener and lists today's stories.
- stories: one entry per news story, in order. "paragraphs": its paragraph numbers. "captions": the numbers of the link
  captions that are about this story (empty if it has none).
  "caption_states_news": read its first caption alone, as a stranger would. True only if it tells them what happened: who
  or what, and what they did or what happened to them. Short and plain is enough: "Cyberattack on Acme School District",
  "Acme Presses Pause on Gemini", "Acme Acquires Beta" and "Acme's SOFAIR Lab Opens" are all true. False for a reaction or greeting ("Sorry to hear about Acme" says
  nothing happened), a question, a discussion thread's title, a slogan, a company or product name on its own, a vague label
  ("Acme screen time update"), or when there is no caption.
  "name": your own heading for the story, always written: it states the news, at most 70 characters, in the style of a
  good caption, adding nothing the paragraphs do not say.
- markets / markets_captions: the paragraphs about stock market movement and the Net Gain Edtech Index, and any captions
  that belong to them.
- watch / watch_captions: the "what to watch" paragraphs and their captions.
- signoff: the closing sign-off line.
- closing: anything said after the sign-off (a note or a correction).
Every paragraph number goes in exactly one place.

Original reporting. For each story decide whether the script itself says that Net Gain did its own reporting: Net Gain (or
the anchor, speaking as "we" or "I" for Net Gain) asked someone for comment or information, or received it from them
directly. A statement that a company did not respond counts, including a bare "did not respond to a request for comment"
in the newscast's own voice, which is Net Gain's request. Another outlet's reporting never counts, however it is
worded. When it applies, "reporting_evidence" is the exact words from that story's paragraphs that show it, copied
character for character, and "reporting_sentence" is one short plain sentence saying only what the script says Net Gain
asked for or received, written as the newsroom ("we"). Do not say Net Gain asked unless the script says it asked. When it does not apply, both are empty strings. Never infer
contact that is not stated.

{K12_PROMPT_RULE}"""

_NET_GAIN_ITSELF = re.compile(r"\b(?:Net Gain|we|us|our|I|me|my)\b")
# "The company did not respond to a request for comment", said in the newscast's own voice, is Net Gain's request. It is not
# when the same words name whose request it was ("did not respond to Reuters", "a request from The Verge").
_UNANSWERED = re.compile(
    r"\b(?:did not|didn't|has not|hasn't|have not|haven't)\s+(?:immediately\s+|yet\s+)?(?:respond(?:ed)?|return(?:ed)?)\b"
    r"[^.]{0,80}\b(?:requests?|inquir(?:y|ies)|messages?)\b", re.I)
_SOMEONE_ELSES = re.compile(r"\b(?:to|from|by)\s+(?:The\s+)?[A-Z0-9]")
_DIVIDER = re.compile(r"^[\s\-*_#\u2013\u2014]*$")
_LINKS_HEADING = re.compile(r"^\**\s*(?:show notes|stories\s*(?:&(?:amp;)?)?\s*(?:names\s*(?:and|&)\s*)?links)\b.*$", re.I)
_LINK_LINE = re.compile(r"^\s*\d+\.\s*.+?\s*\u2014\s*https?://\S.*$")


def body_paragraphs(script):
    """The spoken paragraphs: everything before the numbered link lines, without headings and divider debris."""
    lines = []
    for line in (script or "").replace("\r\n", "\n").split("\n"):
        if _LINK_LINE.match(line) and script_links(line):
            break
        lines.append(line)
    out = []
    for block in re.split(r"\n\s*\n", "\n".join(lines)):
        kept = [l for l in block.split("\n") if not _DIVIDER.match(l) and not _LINKS_HEADING.match(l.strip())]
        text = "\n".join(kept).strip()
        if text:
            out.append(text)
    return out


def captions(script):
    """[(caption, [urls])] in order, consecutive lines with the same caption merged."""
    out = []
    for title, url in script_links(script):
        if out and out[-1][0] == title:
            if url not in out[-1][1]:
                out[-1][1].append(url)
        else:
            out.append((title, [url]))
    return out


def _squash(text):
    text = (text or "").replace("\u2011", "-").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(text.split()).lower()


def problems(plan, count):
    """Why the model's plan cannot be used; an empty list when it can."""
    used = [plan.get("greeting")]
    for story in plan.get("stories") or []:
        used += story.get("paragraphs") or []
    for key in ("markets", "watch", "signoff", "closing"):
        used += plan.get(key) or []
    found = []
    if sorted(used) != list(range(count)):
        found.append("every paragraph must be placed exactly once")
    if plan.get("greeting") != 0:
        found.append("the greeting is the first paragraph")
    if not plan.get("stories"):
        found.append("there are no stories")
    flat = [p for story in plan.get("stories") or [] for p in story.get("paragraphs") or []]
    if flat != sorted(flat) or any(not story.get("paragraphs") for story in plan.get("stories") or []):
        found.append("stories must be in script order and each needs a paragraph")
    return found


def _summary(greeting):
    found = re.search(r"(?:Making news today|Today)\s*:\s*(.+)$", greeting, re.I | re.S)
    if not found:
        return ""
    text = " ".join(found.group(1).split())
    return text[:1].upper() + text[1:]


def reporting_line(story, text):
    """The original-reporting line for a story, or "" unless the quoted words really are in it and are about Net Gain."""
    evidence = (story.get("reporting_evidence") or "").strip()
    sentence = " ".join((story.get("reporting_sentence") or "").split())
    if not evidence or not sentence:
        return ""
    own = _NET_GAIN_ITSELF.search(evidence) or (_UNANSWERED.search(evidence) and not _SOMEONE_ELSES.search(evidence))
    if _squash(evidence) not in _squash(text) or not own:
        logger.warning("Ignoring an original-reporting claim the script does not show: %r", evidence)
        return ""
    if sentence.startswith(LEAD):
        sentence = sentence[len(LEAD):].strip()
    return f"{LEAD} {sentence}"


def assemble(plan, paragraphs, links):
    """The stored shape, with all body text copied from the script's paragraphs."""
    text_of = lambda ids: "\n\n".join(paragraphs[i] for i in ids)

    def urls_of(numbers):
        urls = []
        for n in numbers or []:
            if 1 <= n <= len(links):
                urls += [u for u in links[n - 1][1] if u not in urls]
        return urls

    stories = []
    for story in plan["stories"]:
        text = text_of(story["paragraphs"])
        own = [n for n in story.get("captions") or [] if 1 <= n <= len(links)]
        written = " ".join((story.get("name") or "").split())
        caption = links[own[0] - 1][0] if own else ""
        name = caption if caption and story.get("caption_states_news", True) else written or caption
        if not name:
            raise ValueError("a story has neither a caption nor a heading")
        stories.append({"name": name, "text": text, "urls": urls_of(own), "reporting": reporting_line(story, text)})

    watch = text_of(plan.get("watch") or [])
    watch = re.sub(r"^\s*What to watch for [^:]*:\s*", "", watch, flags=re.I)
    return {
        "v": 1,
        "summary": _summary(paragraphs[plan["greeting"]]),
        "stories": stories,
        "markets": {"text": text_of(plan.get("markets") or []), "urls": urls_of(plan.get("markets_captions"))},
        "watch": {"text": watch[:1].upper() + watch[1:], "urls": urls_of(plan.get("watch_captions"))},
        "closing": text_of(plan.get("closing") or []),
        "correction": {"text": "", "date": ""},
    }


def build_page_content(anthropic_generate, script):
    """The page fields for a script, or None when no attempt produces a usable plan."""
    paragraphs = body_paragraphs(script)
    if len(paragraphs) < 3:
        return None
    links = captions(script)
    message = (
        "PARAGRAPHS\n" + "\n\n".join(f"[{i}] {p}" for i, p in enumerate(paragraphs))
        + "\n\nLINK CAPTIONS\n" + ("\n".join(f"{n}. {title}" for n, (title, _) in enumerate(links, 1)) or "(none)")
    )
    feedback = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            plan = json.loads(anthropic_generate(
                system=SYSTEM_PROMPT, user_content=message + feedback, tools=[], response_schema=RESPONSE_SCHEMA,
            ))
            found = problems(plan, len(paragraphs))
            if not found:
                return assemble(plan, paragraphs, links)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            found = [str(exc)]
        logger.warning("Page layout plan not usable (attempt %d of %d): %s", attempt, MAX_ATTEMPTS, found)
        feedback = "\n\nYOUR PREVIOUS ANSWER WAS NOT USABLE: " + "; ".join(found) + "."
    return None
