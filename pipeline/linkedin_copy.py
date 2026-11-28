"""
The words of an episode's LinkedIn post (operator's format, 2026-11-28). The post is a reason to listen, not a summary:

    Today: <one new fact about story 1>

    ▶ Listen (4½ minutes) or transcript: <link>

    Also in our edtech newscast today:
    • <story 2's name>
    • <story 3's name ...>
    • Today's movement of top public edtech company share prices

    And what each development means for people working in education.

    A new episode every weekday after markets close.

The fixed lines are the operator's own and always appear. The first story is told by the top line, so the bullets are the
other stories' names, word for word: the
captions of its source links (`ng_story_links`), which the editor has already read, so nothing there is rewritten.
Claude writes only the "Today:" sentence, from the final script, and a second, independent call checks it: nothing the
script does not say, a present-tense main verb, no little-known acronyms, and something beyond the headline the reader
already sees on the link card. If no sentence passes, the first story's name takes its place.

The fixed lines are written for Net Gain Edtech. A show in another field needs its own versions (they would become show
settings).
"""

import json
import logging

from metadata_generation import find_style_problems
from text_rules import K12_PROMPT_RULE

logger = logging.getLogger("net_gain.linkedin_copy")

MAX_ATTEMPTS = 5

# Aimed-for length: the opening has to be readable before LinkedIn's "more" cut-off.
OPENING_TARGET = 130
OPENING_LIMIT = 200

OPENING_PREFIX = "Today: "
LIST_HEADER_TODAY = "Also in our edtech newscast today:"
LIST_HEADER_LATER = "Also in this edtech newscast:"
MARKET_TODAY = "Today's movement of top public edtech company share prices"
MARKET_LATER = "How top public edtech company share prices moved"
TAKEAWAY_LINE = "And what each development means for people working in education."
SCHEDULE_LINE = "A new episode every weekday after markets close."

WRITER_SCHEMA = {
    "type": "object",
    "properties": {"opening": {"type": "string"}},
    "required": ["opening"],
    "additionalProperties": False,
}

AUDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "opening_story": {"type": "integer"},
        "unsupported_claims": {"type": "array", "items": {"type": "string"}},
        "opening_main_verbs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"word": {"type": "string"}, "form": {"type": "string", "enum": ["present", "past", "past_participle", "other"]}},
                "required": ["word", "form"],
                "additionalProperties": False,
            },
        },
        "unfamiliar_acronyms": {"type": "array", "items": {"type": "string"}},
        "opening_adds_to_headline": {"type": "boolean"},
        "opening_stands_alone": {"type": "boolean"},
        "opening_reads_naturally": {"type": "boolean"},
    },
    "required": [
        "opening_story", "unsupported_claims", "opening_main_verbs", "unfamiliar_acronyms", "opening_adds_to_headline",
        "opening_stands_alone", "opening_reads_naturally",
    ],
    "additionalProperties": False,
}


class LinkedInCopyError(RuntimeError):
    pass


def story_names(links):
    """The episode's story names in order, each once, exactly as the editor left them (a story with several sources repeats its name)."""
    names, seen = [], set()
    for link in links or []:
        name = " ".join(str((link or {}).get("title") or "").split()) if isinstance(link, dict) else ""
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    return names


def build_writer_prompt(show_name):
    return f"""You write the first line of a LinkedIn post for {show_name}, a short daily audio newscast. The goal of the post is to get a reader to press play. Work only from the final script: state nothing it does not say.

Next to your text the reader sees a link card carrying the episode's HEADLINE, which you are given. Do not repeat it.

Return JSON with one field:
- "opening": ONE sentence about the script's FIRST news story, at most {OPENING_TARGET} characters. It is the first thing read, often the only thing, so it must be a complete, natural sentence that someone who has seen nothing else understands: name who it is about and what happened (never "the data", "the breach" or "the company" with nothing before it to point to). It must also add something the headline does not give: who or how many are affected, how it happened, or what it changes.
  PRESENT TENSE, without distorting when things happened. The MAIN verb of the sentence is always in the simple present or the present perfect: "A breach at UK school software vendor Bromcom has exposed staff and pupil emails at more than 5,000 schools.", "A lawsuit says ...", "... faces ...", "... warns ...". Never make the main verb simple past ("A breach exposed ...", "Clever fixed ..."). Inside a clause that follows a present main verb and reports something finished earlier, use the past, so old events are not told as if happening now: "A lawsuit says OpenAI's systems flagged a teen's violent chats months before a shooting, but leaders refused to call police." Do not begin with "Today": that word is added for you. End with a full stop.

Never join separate facts into a new claim: how widely a company or product is used is not how far an outage or breach reached, and where or when something happened does not tell you who was connected to it. Never give a person a gender (he, she, his, her) or a relationship ("his school") that the script does not state. When a sentence needs more than the script says, say less.

Plain and factual, Associated Press style. No hype, no questions, no clickbait, no emojis, no hashtags, no links. Attribute claims that are only a party's claim ("says", "alleges"). No acronym a general reader would not recognise (widely known ones and company or product names are fine: write "UK regulator", not "ICO"). {K12_PROMPT_RULE}"""


def build_audit_prompt():
    return """You check one draft sentence, the opening of a LinkedIn post, against a newscast's final script. You did not write it. Be strict and literal.

- opening_story: the number (1 = first) of the news story the opening is about, counting only news stories (not the opening summary of headlines, the market segment, "what to watch" or the sign-off); 0 if none.
- unsupported_claims: every statement in the opening that the script does not say or that overstates, changes or invents a detail (a number, a name, who did what, how certain it is). Check especially for two separate facts joined into a new claim (a company's overall reach presented as, or easily read as, the reach of an incident), and for a gender, pronoun or relationship ("his school") the script never states. Empty if everything is supported.
- opening_main_verbs: only the verb or verbs of the MAIN clause of "opening" (leave out verbs inside a clause that follows it, such as what a lawsuit or company says happened, and verbs in "which", "after" or "before" clauses), each with its grammatical form AS WRITTEN: "present", "past" (simple past), "past_participle" (for example the "exposed" in "has exposed"), or "other".
- unfamiliar_acronyms: acronyms in the opening that a general reader may not recognise. Do not list AI, K-12, US, UK, EU, FBI, place abbreviations such as NY and NYC, or company and product names.
- opening_adds_to_headline: true only if the opening gives at least one fact that the headline does not.
- opening_stands_alone: true only if a reader who has seen nothing else would know who the opening is about and what happened.
- opening_reads_naturally: true only if the opening is a grammatical, natural sentence a news editor would pass: nothing dangling or misplaced, and no finished past event told as if it were happening now."""


def clean_opening(text):
    line = " ".join(str(text or "").split()).lstrip("•-▶ ").strip()
    return line[6:].strip() if line.lower().startswith("today:") else line


def judge(opening, audit):
    """(hard, soft) lists of plain-English problems. A sentence with a hard problem is never posted."""
    hard, soft = [], []
    if not opening:
        hard.append("the opening is empty")
    if audit.get("opening_story") != 1:
        hard.append("the opening must be about the script's first news story")
    hard += [f"not supported by the script: {claim}" for claim in audit.get("unsupported_claims") or []]
    # Code decides what breaks the tense and acronym rules; the checker only labels words (see metadata_generation).
    style = find_style_problems(
        {"title_style": {"captivate_title": {"verbs": audit.get("opening_main_verbs") or [], "unfamiliar_acronyms": []}}},
        {"captivate_title": opening},
    )
    hard += [f"opening: {sentence}" for sentence in style.get("captivate_title", [])]
    if len(opening) > OPENING_LIMIT:
        hard.append(f"the opening is {len(opening)} characters; the limit is {OPENING_LIMIT}")

    style = find_style_problems(
        {"title_style": {"captivate_title": {"verbs": [], "unfamiliar_acronyms": audit.get("unfamiliar_acronyms") or []}}},
        {"captivate_title": opening},
    )
    soft += style.get("captivate_title", [])
    if audit.get("opening_adds_to_headline") is False:
        soft.append("the opening only repeats the headline; add a fact the headline does not give")
    if audit.get("opening_stands_alone") is False:
        soft.append("the opening does not make sense on its own; say who it is about and what happened")
    if audit.get("opening_reads_naturally") is False:
        soft.append("the opening does not read as natural, accurate news English; for something already done, use 'has ...'")
    if len(opening) > OPENING_TARGET:
        soft.append(f"the opening is {len(opening)} characters; aim for {OPENING_TARGET} or fewer")
    return hard, soft


def write_opening(generate_fn, show_name, headline, script):
    """
    The "Today:" sentence. A sentence with only soft problems is kept as a fall-back while better ones are tried; raises
    LinkedInCopyError when none is safe to post.
    """
    if not (script or "").strip():
        raise LinkedInCopyError("The episode has no final script.")
    base = f"HEADLINE on the link card: {headline}\n\nFinal script:\n{script}"
    feedback, best, hard = "", None, []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        opening = clean_opening(json.loads(generate_fn(
            system=build_writer_prompt(show_name), user_content=base + feedback, tools=[], response_schema=WRITER_SCHEMA)).get("opening"))
        audit = json.loads(generate_fn(
            system=build_audit_prompt(), user_content=f"{base}\n\nDRAFT OPENING:\n{opening}", tools=[], response_schema=AUDIT_SCHEMA))
        hard, soft = judge(opening, audit)
        if not hard and not soft:
            return opening
        logger.warning("LinkedIn opening attempt %d/%d: hard=%s soft=%s", attempt, MAX_ATTEMPTS, hard, soft)
        if not hard and (best is None or len(soft) < best[0]):
            best = (len(soft), opening)
        feedback = f"\n\nYOUR PREVIOUS ATTEMPT:\n{opening}\nFIX THESE:\n- " + "\n- ".join(hard + soft)
    if best:
        return best[1]
    raise LinkedInCopyError(f"No opening passed the checks after {MAX_ATTEMPTS} attempts: {'; '.join(hard)}")


def minutes_label(seconds):
    """The length to the nearest half minute: 267 -> '4½ minutes', 241 -> '4 minutes'; '' when it is not known."""
    try:
        halves = int(float(seconds or 0) / 30 + 0.5)
    except (TypeError, ValueError):
        return ""
    if halves < 2:
        return ""
    whole, half = divmod(halves, 2)
    return "1 minute" if (whole, half) == (1, 0) else f"{whole}{'½' if half else ''} minutes"


def assemble(opening, names, url, seconds, same_day):
    """
    The post as plain-text blocks. The top line tells the first story, so the list carries the others. `opening` is None
    when no sentence could be written: the first story's name is then the top line. `same_day` is False for a post made after the episode's own day: it then says
    nothing is "today".
    """
    if not names:
        raise LinkedInCopyError("The episode has no story names.")
    first = opening or names[0]
    length = minutes_label(seconds)
    listen = f"▶ Listen ({length}) or transcript: {url}" if length else f"▶ Listen or transcript: {url}"
    bullets = [*names[1:], MARKET_TODAY if same_day else MARKET_LATER]
    return "\n\n".join([
        (OPENING_PREFIX if same_day else "") + first,
        listen,
        "\n".join([LIST_HEADER_TODAY if same_day else LIST_HEADER_LATER] + [f"• {line}" for line in bullets]),
        TAKEAWAY_LINE,
        SCHEDULE_LINE,
    ])
