"""
Topics and entities per episode (internal linking, 2026-11-19; rebuilt the same day after an audit of the first version).

Each published newscast is tagged with the named things it covers - companies, organizations, places and a short, fixed list
of recurring topics - so the website can link related newscasts to each other and build one page per topic (plugin:
class-entities.php, class-topic-pages.php). Tags are stored on the internal episode record as `ng_entities`: a list of
{name, slug, kind, note, parent, level, evidence}. `note` is one factual sentence on what the newscast said about the tag (a line
in the topic page's timeline); `parent` is the slug of the containing place (district -> province or state -> country); `evidence`
is the sentence of the script that justifies the tag.

Why the first version failed (audit of all 42 scripts): one unconstrained judgment call per episode, capped at six tags, told
to tag only "main subjects". It dropped organizations that appeared in the closing "what to watch" line (OASBO), skipped
provinces and states in favour of districts (British Columbia: 8 episodes, 0 tags), and let a topic tag stand with no
supporting story (M&A on a day with no deal). This version fixes that in code, not only in the prompt:

  1. The model walks the script story by story (and the closing calendar) and tags each one; the places of a story are a
     chain - local place, then province or state, then country.
  2. Every tag must carry a VERBATIM sentence from the script. Code checks the sentence is really in the script and that the
     tag's name is supported by it; a tag that fails is dropped. This is what stops a topic tag with no story behind it.
  3. Topics come from a fixed list with written criteria (TOPICS); anything else is dropped.
  4. A name scan (gazetteer.py plus every name tagged on earlier episodes) finds places and organizations the model skipped.
     Each hit is only a candidate until a second, cheap model call confirms the sentence is really about that place or
     organization ("Washington", "Georgia", "New York Times").
  5. The cap is 32 tags (the site shows the best few as chips; the rest feed the topic pages). The first run capped at 16 and the
     cap bound on 35 of 42 episodes, silently dropping the places that sort last.

Tagging review (2026-11-30): "the daily market recap is no reason for a topic" was only a line in the prompt, so quotes from
the recap and the closing calendar still produced topic tags (mergers on a day with no deal story; stocks on most days).
Code now accepts a topic only on a sentence from a news story (news_paragraphs). Privacy tags had gone to plain breach
reports, so each one now gets a second look at its whole story (check_privacy). Companies, organizations and places are
still tagged from the whole script.

Names review (2026-12-08): Edupoint and 3P Learning were missing although the scripts named them, and so were many
organizations (Learning Forward on three days running). Companies and organizations rested on the one
tagging call, which also had to work out places, topics and notes at low effort. The name scan could not back it up: it only
knows places, a few agencies and names tagged before, so a name missed once stayed missed. find_names() is now a second call
whose only job is to list every company and organization the narration names; code keeps one only when it is really written
in the script.
Products are deliberately not tagged (operator, 2026-12-08).

Standing rules kept in code: the model reads the SPOKEN script only (the numbered "Stories & links" captions can carry a name an
editor deliberately cut from the narration); individual people and criminal groups are never tags; the home country and the
show's sponsor are never tags; extraction is enrichment, so ensure_entities() never raises.
"""

import json
import logging
import re
import unicodedata

import gazetteer
from text_rules import K12_PROMPT_RULE, apply_text_rules

logger = logging.getLogger("net_gain.entities")

KINDS = ("company", "organization", "place", "topic")
NAME_KINDS = ("company", "organization")    # what the second pass, find_names(), looks for
LEVELS = ("local", "region", "country")
MAX_ENTITIES = 32
MAX_NAME_CHARS = 90    # "North Carolina Principals and Assistant Principals' Association" is 63
MAX_NOTE_CHARS = 240
MAX_CANDIDATES = 40

# The fixed topic list. Slugs are the page addresses (/edtech/topics/{slug}/), so a name is never changed once published.
# A new topic is added here (and its blurb in the plugin's Net_Gain_Entities::topic_blurbs()) on purpose, never by the model.
TOPICS = {
    "K-12 AI policy": "Rules, policies, guidance, legislation or official positions on how AI may be used in or around schools: board policies, state frameworks, bans, safety standards, lawsuits over AI. A vendor's AI feature launch alone is NOT policy.",
    # "Ransomware attacks on schools" until 2026-11-30; most of what it held was other kinds of attack. The plugin redirects the old page.
    "Cyberattacks": "A cyberattack, ransomware incident, phishing campaign, data-theft claim or breach at a school, district, college or education technology vendor, including its follow-ups, arrests, lawsuits and notifications.",
    "Student data privacy": "A story about the rules or practices for collecting, using, sharing or protecting student or staff personal data: a privacy law, regulation, standard or policy; a privacy statement; or a lawsuit, court filing, ruling or regulator investigation about that. A report of a breach or attack (what was taken, who was affected, notices sent, advice that follows) belongs under Cyberattacks, not here.",
    "E-Rate program": "The FCC's E-Rate school and library connectivity funding program: its rules, proceedings, comment deadlines and funding.",
    "Edtech mergers and acquisitions": "An announced, completed or progressing acquisition, merger, takeover bid or sale of an education or education technology company. Share-price moves, earnings or financing alone do NOT count.",
    "Edtech stocks and earnings": "A specific company's earnings report, guidance change, analyst action or notable share-price move (about 5% or more, or one the script explains) at a publicly traded education company. The routine daily Net Gain Edtech Index recap at the end of every episode does NOT count by itself: tag this only when the script reports one of those specific developments.",
    "Edtech funding and investment": "Venture rounds, grants and other investment in education technology companies or programs. Acquisitions belong under mergers.",
    "Student online safety": "Rules, studies or incidents about children's safety online: social media, screen time, chatbots and companion apps, cellphone bans.",
    "Edtech product launches": "A company launching or materially updating a product or feature for schools, colleges or learners.",
}


def topic_name(name):
    """The topic list spells K-12 with the house non-breaking hyphen, like every other generated text."""
    return apply_text_rules(name)


def slugify(name):
    """URL-safe key for an entity name. The plugin trusts this stored value, so a name keeps the same page address
    for as long as it is spelled the same way (K-12's non-breaking hyphen becomes an ordinary one)."""
    text = re.sub("[‐-―−]", "-", name or "")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("&", " and ")).strip("-")


TOPIC_BY_SLUG = {slugify(name): topic_name(name) for name in TOPICS}

_HEADING_LINE = re.compile(r"^\W*(?:show notes|stories\s*(?:&(?:amp;)?|and)?\s*(?:names\s*(?:and|&)\s*)?links)\b.*$", re.I)


def spoken_script(final_script):
    """The narration only: everything before the numbered link lines, and without the heading that introduces them."""
    lines = (final_script or "").splitlines()
    cut = len(lines)
    for index, line in enumerate(lines):
        if re.match(r"^\s*\d+\.\s*.+?\s*—\s*https?://\S", line):
            cut = index
            break
    body = lines[:cut]
    while body and (not body[-1].strip() or _HEADING_LINE.match(body[-1].strip().strip("*_ ")) or set(body[-1].strip()) <= set("-*–—_ ")):
        body.pop()
    return "\n".join(body).strip()


def news_paragraphs(final_script, show_name):
    """
    The paragraphs that report news: the opening preview and the stories. Every script goes on to the market recap, the
    "what to watch" calendar and the sign-off, and none of those is a reason for a topic. The recap is the last paragraph
    before the calendar that names the show's index and speaks of the market (a story may mention the index in passing).
    A script with none of these markers is all news.
    """
    script = spoken_script(final_script)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", script) if p.strip()]
    if len(paragraphs) < 3:
        paragraphs = [p.strip() for p in script.split("\n") if p.strip()]
    words = str(show_name or "").split()
    signoff = r"that.s\s+" + r"\s+".join(map(re.escape, words)) + r"\s+for\b" if words else r"(?!)"
    end = len(paragraphs)
    for index, paragraph in enumerate(paragraphs):
        if index and re.match(r"\W*(?:what to watch\b|" + signoff + ")", paragraph, re.I):
            end = index
            break
    index_name = r"\s+".join(map(re.escape, words + ["Index"]))
    recap = [i for i in range(1, end) if re.search(index_name, paragraphs[i], re.I) and re.search(r"\bmarkets?\b", paragraphs[i], re.I)]
    if recap:
        end = recap[-1]
    else:
        opening = r"\W*the\s+(?:[\w-]+\s+){0,2}markets\s+(?:were|trended)\b"
        end = next((i for i in range(1, end) if re.match(opening, paragraphs[i], re.I)), end)
    return paragraphs[:end]


def norm(text):
    """Text reduced for matching: quotes and dashes unified (the non-breaking K-12 hyphen included), markdown emphasis
    removed, case folded, whitespace collapsed."""
    text = str(text or "")
    text = re.sub("[‘’ʼ]", "'", text)
    text = re.sub("[“”]", '"', text)
    text = re.sub("[‐-―−]", "-", text)
    text = text.replace("*", "").replace("_", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_script(quote, script_norm):
    """True when the quoted sentence really is in the script. A quote may skip text with an ellipsis; every piece must appear."""
    pieces = [p.strip(" .,;:!?\"'") for p in re.split(r"\.{3}|…", norm(quote))]
    pieces = [p for p in pieces if len(p) >= 12]
    return bool(pieces) and all(p in script_norm for p in pieces)


_GENERIC = {"school", "schools", "district", "districts", "public", "county", "the", "of", "and", "for", "inc", "corp", "corporation",
            "group", "company", "education", "educational", "board", "city", "state", "united", "department", "national", "international",
            "university", "college", "association", "program", "limited", "plc", "llc", "ltd"}


def name_supported(name, quote):
    """True when the quote actually names the tag: a distinctive word of the name, the name's initials (FCC), or a known short form
    of it (gazetteer aliases) is in it."""
    quote_n = norm(quote)
    words = re.findall(r"[A-Za-z0-9]+", name)
    tokens = [w.lower() for w in words if w.lower() not in _GENERIC and len(w) >= 2]
    initials = "".join(w[0] for w in words if w[0].isupper()).lower()
    if not tokens and len(initials) < 2:
        return True
    if any(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", quote_n) for t in tokens):
        return True
    for spoken, canonical in list(gazetteer.ORG_ALIASES.items()) + list(gazetteer.PLACE_ALIASES.items()):
        if canonical == name and re.search(r"(?<![A-Za-z0-9])" + re.escape(spoken) + r"(?![A-Za-z0-9])", str(quote)):
            return True
    return len(initials) >= 2 and bool(re.search(r"(?<![a-z0-9])" + re.escape(initials) + r"(?![a-z0-9])", re.sub(r"[.]", "", quote_n)))


_GAZETTEER_PLACES = {name for name, _k, _p, _l in gazetteer.places()}


def inferred_place(name, kind, level):
    """A province, state or country the model added because a local place in the story sits in it. The sentence names the local place,
    not the province, so the name is not checked against the quote - but only gazetteer places may be inferred this way."""
    return kind == "place" and level in ("region", "country") and name in _GAZETTEER_PLACES


# ------------------------------------------------------------------ the model's job


def _topic_lines():
    return "\n".join(f"- {topic_name(name)}: {definition}" for name, definition in TOPICS.items())


def build_system_prompt(show_name):
    return (
        f'You tag each episode of "{show_name}", a daily audio newscast, with the named things it covers, so listeners and search '
        "engines can find every newscast about the same company, organization, place or topic. Go through the script STORY BY STORY, "
        "in order, and then through the closing \"what to watch\" lines, which also name organizations and events. Do not skip a story.\n\n"
        "TAGS (for each story, list every tag that applies)\n"
        "- company: a business or vendor (software, services, publishers, edtech companies, investors).\n"
        "- organization: a non-profit, association, conference host, union, agency, court, regulator, legislature, university or "
        "research body. A school district, school board or school is NOT an organization: it is a place (below). A conference or event named in the script counts through its host (OASBO, EDUCAUSE, CITE).\n"
        "- place: where a story happens, including every school district, school board and school (always kind place, level \"local\"). Give the CHAIN: the local place (district, school, city, college) with level \"local\"; its "
        "province or state with level \"region\"; its country with level \"country\", linking each to the next one up with `parent`. "
        "Always include the province or state of a story's place, even when the script names only the district, and the country when "
        "it is not the United States. Never tag the United States, and never tag \"America\".\n"
        "- topic: ONLY a topic from this fixed list, spelled exactly as written, and ONLY when the story is mainly about it as the "
        "definition says:\n" + _topic_lines() + "\n\n"
        "RULES\n"
        "- A topic must discriminate: it belongs on an episode only when that episode has a NEWS STORY that is mainly about it. "
        "Topics NEVER come from the daily market recap, the closing \"what to watch\" calendar or the sign-off, however newsworthy "
        "the line; companies, organizations and places named there are still tagged. A topic's `quote` must be a sentence from "
        "the news story itself.\n"
        "- Every tag needs `quote`: ONE sentence copied EXACTLY, character for character, from the script that shows why the tag "
        "applies (at most 40 words). If you cannot copy a sentence that supports the tag, do not give the tag.\n"
        "- NEVER tag an individual person, and never a criminal group, ransomware gang or threat actor. Those names are an "
        "editorial decision and are not tags. Do not tag the show or its sponsor.\n"
        "- Use the common full name (Frontline Education, not Frontline; PowerSchool, not PowerSchool Group LLC; Federal "
        "Communications Commission, not FCC). The user message lists names already in use: when a tag is the same thing as one of them, "
        "copy that spelling exactly.\n"
        "- note: ONE factual sentence, at most 35 words, saying what this episode reported about the tag. Use only what the script says. "
        "No opinion, no names of individuals, no hype, no URLs. For a place or organization that is only named in the calendar, say what "
        "is scheduled.\n"
        f"- {K12_PROMPT_RULE}"
    )


def build_user_message(episode_date, script, known):
    names = sorted(known) if known else []
    listing = "\n".join(f"- {name}" for name in names) if names else "(none yet)"
    return f"Episode date: {episode_date}\n\nNAMES ALREADY IN USE (reuse the spelling exactly when they fit):\n{listing}\n\nSCRIPT:\n{script}"


_TAG_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "level": {"type": "string", "enum": list(LEVELS) + [""]},
        "parent": {"type": "string"},
        "quote": {"type": "string"},
        "note": {"type": "string"},
    },
    "required": ["name", "kind", "level", "parent", "quote", "note"],
    "additionalProperties": False,
}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "stories": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"summary": {"type": "string"}, "tags": {"type": "array", "items": _TAG_SCHEMA}},
                "required": ["summary", "tags"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["stories"],
    "additionalProperties": False,
}

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "keep": {"type": "boolean"}, "note": {"type": "string"}},
                "required": ["id", "keep", "note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["decisions"],
    "additionalProperties": False,
}


# ------------------------------------------------------------------ checking what the model returned


def _clean_note(note):
    note = re.sub(r"\s+", " ", str(note or "")).strip()
    if re.search(r"https?://", note):
        return ""
    if len(note) > MAX_NOTE_CHARS:
        note = note[: MAX_NOTE_CHARS - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return note


_DISTRICT = re.compile(r"\b(school district|public schools|school division|school board|schools|unified|independent school district|isd|usd)\b", re.I)
_AGENCY = re.compile(r"\b(state board|department|ministry|association|council|commission|college|university|institute|foundation|union|federation|"
                     r"coalition|consortium|alliance|broadband|network|week)\b", re.I)


_MUNICIPALITY = re.compile(r"^(?:the\s+)?(?:borough|city|town|village|township|municipality|county|parish)\s+of\s+(.+)$", re.I)


def municipality_place(name):
    """"Spotswood" for "Borough of Spotswood" (also City, Town, Village, Township, Municipality, County, Parish of ...), else None. A
    municipality is the place itself, so it is one tag, named the way the place is, and never a second tag as an organization."""
    match = _MUNICIPALITY.match(str(name or "").strip())
    return match.group(1).strip() if match and match.group(1).strip() else None


def normalized_kind(name, kind):
    """A school district or school board is a PLACE (it sits in a province or state and belongs to its page tree), however the model
    labelled it; agencies, colleges and associations that merely have "schools" in their name stay organizations."""
    if kind in ("company", "organization") and _DISTRICT.search(name) and not _AGENCY.search(name):
        return "place"
    return kind


def _tag(name, kind, note="", parent="", level="", evidence=""):
    return {"name": name, "slug": slugify(name), "kind": kind, "note": note, "parent": parent, "level": level, "evidence": evidence}


def flatten_and_verify(raw, script, known=None, dropped=None, news=None):
    """The model's per-story tags as one deduplicated list. Every tag has a verified quote and a supported name, topics are on the
    fixed list, known spellings are restored. `news`, when given, is the text of the news stories: a topic's quote must come
    from it. Anything that fails is dropped and (when `dropped` is a list) recorded."""
    known = known or {}
    by_slug = {slugify(n): n for n in known}
    script_n = norm(script)
    news_n = None if news is None else norm(news)
    tags, order = {}, []

    def drop(name, why):
        logger.info("Dropped tag %r: %s", name, why)
        if dropped is not None:
            dropped.append((name, why))

    for story in (raw or {}).get("stories") or []:
        for item in story.get("tags") or []:
            name = re.sub(r"\s+", " ", str(item.get("name") or "")).strip()
            kind = item.get("kind")
            slug = slugify(name)
            quote = str(item.get("quote") or "").strip()
            if not name or not slug or kind not in KINDS or len(name) > MAX_NAME_CHARS:
                drop(name, "malformed")
                continue
            place_name = municipality_place(name) if kind in ("company", "organization") else None
            if place_name:
                name, slug, kind = place_name, slugify(place_name), "place"
            kind = normalized_kind(name, kind)
            if slug in gazetteer.CANONICAL_NAMES:
                name = gazetteer.CANONICAL_NAMES[slug]
                slug = slugify(name)
            if slug in gazetteer.NEVER_TAG or gazetteer.is_publication(slug):
                continue
            if kind == "topic":
                if slug not in TOPIC_BY_SLUG:
                    drop(name, "topic is not on the fixed list")
                    continue
                name = TOPIC_BY_SLUG[slug]
            elif slug in by_slug:
                name = by_slug[slug]
            if not quote_in_script(quote, script_n):
                drop(name, "its quote is not in the script")
                continue
            if kind == "topic" and news_n is not None and not quote_in_script(quote, news_n):
                drop(name, "its quote is not from a news story")
                continue
            level = item.get("level") if item.get("level") in LEVELS else ""
            if kind != "topic" and not inferred_place(name, kind, level) and not name_supported(name, quote):
                drop(name, "its quote does not name it")
                continue
            parent = slugify(str(item.get("parent") or "")) if kind == "place" else ""
            if kind == "place" and not level:
                level = gazetteer.place_level(name)
            if slug in tags:
                existing = tags[slug]
                note = _clean_note(item.get("note"))
                if note and note not in existing["note"] and len(existing["note"]) + len(note) + 1 <= MAX_NOTE_CHARS:
                    existing["note"] = (existing["note"] + " " + note).strip()
                if not existing["parent"] and parent:
                    existing["parent"] = parent
                continue
            tags[slug] = _tag(name, kind, _clean_note(item.get("note")), parent, level if kind == "place" else "", quote)
            order.append(slug)
    return [tags[s] for s in order]


def apply_place_chain(tags):
    """Gazetteer places get their gazetteer parent and level (British Columbia sits under Canada); a place whose parent is named
    but not tagged gets the parent as a tag too, with the child's sentence as its evidence. The home country is never a parent."""
    gaz = {name: (parent, level) for name, _kind, parent, level in gazetteer.places()}
    gaz_by_slug = {slugify(name): name for name in gaz}
    by_slug = {t["slug"]: t for t in tags}

    def ensure_parent(child):
        parent = child["parent"]
        if not parent:
            return
        if parent in gazetteer.NEVER_TAG or parent == child["slug"]:
            child["parent"] = ""
            return
        if parent in by_slug:
            return
        name = gaz_by_slug.get(parent) or parent.replace("-", " ").title()
        grand, level = gaz.get(name, (None, "region"))
        added = _tag(name, "place", "", slugify(grand) if grand else "", level, child["evidence"])
        tags.append(added)
        by_slug[added["slug"]] = added
        ensure_parent(added)

    for tag in list(tags):
        if tag["kind"] != "place":
            continue
        if tag["name"] in gaz:
            parent_name, level = gaz[tag["name"]]
            tag["level"] = level
            if parent_name:
                tag["parent"] = slugify(parent_name)
        ensure_parent(tag)
    return tags


# ------------------------------------------------------------------ every company and organization named

NAMES_SCHEMA = {
    "type": "object",
    "properties": {
        "names": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "as_written": {"type": "string"},
                    "name": {"type": "string"},
                    # only NAME_KINDS become tags; the rest give the model somewhere to put what is neither
                    "kind": {"type": "string", "enum": list(NAME_KINDS) + ["product", "person", "criminal_group", "other"]},
                    "note": {"type": "string"},
                },
                "required": ["as_written", "name", "kind", "note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["names"],
    "additionalProperties": False,
}

# A name that ENDS like this is a district or school (a place), whatever else is in it.
_SCHOOL_NAME = re.compile(r"\b(school district|school division|school board|public schools|(?:high|elementary|middle|secondary) school|isd)$", re.I)


def build_names_prompt(show_name):
    return (
        f'You index "{show_name}", a daily audio newscast. Your only job is to list EVERY company and organization the script '
        "names, anywhere in it: the opening preview, every news story, the market recap and the closing \"what to watch\" lines. "
        "One counts however briefly it appears: a partner named in passing, the owner of a brand, one name in a list, an "
        "investor, a conference host. Read sentence by sentence and do not stop at the main subjects.\n\n"
        "- company: a business, including vendors, publishers, investors and the business behind a service that shares its name "
        "(Duolingo, Spotify). A subsidiary named as a business counts.\n"
        "- organization: a non-profit, association, union, foundation, political party, government department, agency, regulator, "
        "legislature, court, university or research body. An office, committee or unit inside a larger body counts as that body. "
        "A conference counts through its host: give the host organization when the script names or clearly implies one, and "
        "nothing for an event title alone. A school, school district or school board is NOT an organization (use other).\n"
        "- product: a product, app, platform or brand sold by a company with a DIFFERENT name (Mathletics is a product of 3P "
        "Learning), or a feature of one. Products are not companies. When a company's name is written together with its product's "
        "(\"Edupoint Synergy\"), give the company its own entry.\n"
        "- person: any individual. criminal_group: any hacking group, ransomware gang or threat actor. other: anything else.\n"
        "Never list as a company or organization: stock indexes, stock exchanges and their panels; a news outlet, website or "
        "leak-site tracker named only as where information came from; a national government as a whole (\"the UK government\"); "
        "the show, its index or its sponsor. YouTube, Instagram, Facebook, Threads and Snapchat are products, not companies.\n\n"
        "as_written: the name copied EXACTLY as the script writes it. name: its common full name (Frontline Education for "
        "Frontline; Federal Communications Commission for FCC). A body whose name many countries or states could have gets the "
        "country or state the script is talking about (UK Parliament, Dutch House of Representatives, Nigeria Federal Ministry of "
        "Education). The user message lists names already in use: when it is the same body, copy that spelling exactly, and list "
        "it even if it is already tagged on this episode. note: ONE factual sentence, at most 35 words, on what the script said "
        "about it, using only the script. No opinion, no names of individuals, no URLs. "
        f"{K12_PROMPT_RULE}"
    )


_LEGAL_WORDS = {"the", "inc", "incorporated", "corp", "corporation", "ltd", "limited", "llc", "plc", "co", "company"}
NEVER_NAME = {"nasdaq", "nasdaq-composite", "nyse", "new-york-stock-exchange", "s-and-p-500", "wall-street",
              "russell-microcap-index", "ftse-russell-microcap-index", "nasdaq-hearings-panel",
              # products of companies with other names, which the model tends to file as companies
              "youtube", "instagram", "facebook", "threads", "whatsapp", "snapchat", "chatgpt", "gemini"}


def name_key(name):
    """One key for the spellings of a name: legal endings and full stops do not make a different thing (Boxlight, Boxlight Corporation)."""
    words = [w for w in slugify(str(name or "").replace(".", "")).split("-") if w and w not in _LEGAL_WORDS]
    return "-".join(words)


def _sentence_with(written, sentences):
    pattern = re.compile(r"(?<![a-z0-9])" + re.escape(norm(written)) + r"(?![a-z0-9])")
    return next((s for s in sentences if pattern.search(norm(s))), None)


def _fuller_form(name, written):
    """True when `name` is what the script wrote, or that with words added: "UK Parliament" for "Parliament". Names made only of
    common words (Department for Education) cannot be matched any other way."""
    words = set(name_key(written).split("-")) - {""}
    return bool(words) and words <= set(name_key(name).split("-"))


def _name_sentences(script):
    """Sentences, not broken after "U.S." or "U.K." (the name that follows would be cut off from its own beginning)."""
    out = []
    for sentence in _sentences(script):
        if out and re.search(r"\b[A-Z]\.[A-Z]\.$", out[-1]):
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return out


def _ask_names(anthropic_generate, show_name, script, in_use, listed=None):
    names = "\n".join(f"- {n}" for n in sorted(in_use)) or "(none yet)"
    again = ""
    if listed is not None:
        again = ("\n\nALREADY LISTED FOR THIS EPISODE. Read the script again and give ONLY what is missing from this list; an empty "
                 "list is the right answer when nothing is:\n" + ("\n".join(f"- {n}" for n in sorted(listed)) or "(nothing)"))
    text = anthropic_generate(system=build_names_prompt(show_name),
                              user_content=f"NAMES ALREADY IN USE:\n{names}{again}\n\nSCRIPT:\n{script}",
                              tools=[], response_schema=NAMES_SCHEMA, effort="medium")
    return json.loads(text).get("names") or []


def _names_a_person(note, items):
    """True when the note contains the surname of someone the same reading listed as a person."""
    surnames = [words[-1] for i in items if i.get("kind") == "person" for words in [re.findall(r"[\w'-]{3,}", str(i.get("as_written") or ""))] if words]
    return any(re.search(r"(?<![\w])" + re.escape(surname) + r"(?![\w])", note) for surname in surnames)


def _new_name_tags(items, script, have, known, dropped=None, people=()):
    """The model's items that are companies or organizations, really written in the script and not yet in `have` (which grows)."""
    known_by_key = {name_key(n): (n, kind) for n, kind in known.items() if kind in NAME_KINDS}
    sentences = _name_sentences(script)
    found = []
    for item in items:
        kind = item.get("kind")
        name = re.sub(r"\s+", " ", str(item.get("name") or "")).strip()
        written = re.sub(r"\s+", " ", str(item.get("as_written") or "")).strip()
        if kind not in NAME_KINDS or not name or not written or len(name) > MAX_NAME_CHARS:
            continue
        if normalized_kind(name, kind) == "place" or _SCHOOL_NAME.search(name) or municipality_place(name):
            continue
        name, kind = known_by_key.get(name_key(name), (name, kind))    # one spelling and one kind per name across the archive
        name = gazetteer.CANONICAL_NAMES.get(slugify(name), name)
        slug = slugify(name)
        if slug in gazetteer.NEVER_TAG or gazetteer.is_publication(slug) or slug in NEVER_NAME or slug.startswith("edsby") or slug in TOPIC_BY_SLUG:
            continue
        key, written_key = name_key(name), name_key(written)
        if not slug or key in have or written_key in have:
            continue
        sentence = _sentence_with(written, sentences)
        if sentence is None:
            why = "it is not written in the script"
        elif not (_fuller_form(name, written) or name_supported(name, sentence) or name_supported(name, written)):
            why = "its sentence does not name it"
        else:
            why = None
        if why:
            logger.info("Dropped name %r: %s", name, why)
            if dropped is not None:
                dropped.append((name, why))
            continue
        have |= {key, written_key}
        note = _clean_note(item.get("note"))
        if _names_a_person(note, list(items) + list(people)):    # a public line about a company must not name anyone
            note = ""
        found.append(_tag(name, kind, note, "", "", sentence))
    return found


def find_names(anthropic_generate, show_name, final_script, tags, known=None, dropped=None):
    """The companies and organizations the narration names that `tags` does not have, as new tags. Asked twice: one reading
    misses a few names, so the second is shown what the first found and asked only for the rest."""
    known = known or {}
    script = spoken_script(final_script)
    in_use = {n for n, kind in known.items() if kind in NAME_KINDS or not kind} | {t["name"] for t in tags if t["kind"] in NAME_KINDS}
    have = {name_key(t["name"]) for t in tags}
    first = _ask_names(anthropic_generate, show_name, script, in_use)
    found = _new_name_tags(first, script, have, known, dropped)
    try:
        listed = {str(i.get("name") or "") for i in first} | {t["name"] for t in tags if t["kind"] in NAME_KINDS}
        second = _ask_names(anthropic_generate, show_name, script, in_use, listed - {""})
        found += _new_name_tags(second, script, have, known, dropped, people=first)
    except Exception:    # the second reading only adds
        logger.warning("The second names reading failed; keeping the first.", exc_info=True)
    return found


# ------------------------------------------------------------------ the name scan


def _sentences(script):
    flat = re.sub(r"\s*\n+\s*", " ", script)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'“])", flat) if s.strip()]


def scan_names(known=None):
    """[(spoken form, canonical name, kind, parent_name, level)] to look for in every script."""
    out = []
    for name, kind, parent, level in gazetteer.places():
        out.append((name, name, kind, parent, level))
    for spoken, canonical in gazetteer.PLACE_ALIASES.items():
        out.append((spoken, canonical, "place", gazetteer.place_parent(canonical), gazetteer.place_level(canonical)))
    for spoken, canonical in gazetteer.ORG_ALIASES.items():
        out.append((spoken, canonical, "organization", None, ""))
    for name, kind in (known or {}).items():
        if kind in ("company", "organization", "place") and len(name) >= 4:
            out.append((name, name, kind, None, "local" if kind == "place" else ""))
    return out


def gazetteer_candidates(script, tags, known=None):
    """Names the script says that the model did not tag: [{id, name, kind, parent, level, sentence}], at most MAX_CANDIDATES."""
    have = {t["slug"] for t in tags}
    sentences = _sentences(script)
    candidates, seen = [], set()
    for spoken, canonical, kind, parent, level in scan_names(known):
        slug = slugify(canonical)
        if slug in have or slug in seen or slug in gazetteer.NEVER_TAG or gazetteer.is_publication(slug):
            continue
        pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(spoken) + r"(?![A-Za-z0-9])")
        hit = next((s for s in sentences if pattern.search(s)), None)
        if hit is None:
            continue
        seen.add(slug)
        candidates.append({"id": len(candidates), "name": canonical, "kind": kind, "parent": parent or "", "level": level, "sentence": hit})
        if len(candidates) >= MAX_CANDIDATES:
            break
    return candidates


def build_verify_prompt():
    return (
        "You confirm names found by a text search of a news script. Each candidate is a place or organization name and the sentence "
        "where it was found. Say keep=true only when the sentence is really about THAT place or organization, in a news story or in "
        "the schedule of upcoming events. keep=false when the match is a different thing (the state of Washington versus a "
        "Washington-based company's name or the city; the country Georgia versus the state; the New York Times is not New York; a "
        "person's surname; a sponsor message). For each kept candidate give `note`: ONE factual sentence, at most 35 words, saying what "
        "the script reports about it, using only the sentence given. No opinion, no names of individuals, no URLs. "
        f"{K12_PROMPT_RULE}"
    )


def verify_candidates(anthropic_generate, candidates):
    if not candidates:
        return []
    listing = "\n".join(f'{c["id"]} | {c["name"]} ({c["kind"]}) | {c["sentence"]}' for c in candidates)
    text = anthropic_generate(system=build_verify_prompt(), user_content=listing, tools=[], response_schema=VERIFY_SCHEMA)
    decisions = {d["id"]: d for d in json.loads(text).get("decisions") or [] if isinstance(d, dict) and "id" in d}
    kept = []
    for candidate in candidates:
        decision = decisions.get(candidate["id"])
        if decision and decision.get("keep"):
            kept.append(dict(candidate, note=_clean_note(decision.get("note"))))
    return kept


# ------------------------------------------------------------------ the second look at privacy tags

PRIVACY_SLUG = "student-data-privacy"

PRIVACY_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "keep": {"type": "boolean"}, "quote": {"type": "string"}, "note": {"type": "string"}},
                "required": ["id", "keep", "quote", "note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["decisions"],
    "additionalProperties": False,
}


def build_privacy_prompt():
    return (
        'You decide whether each news story belongs under the topic "Student data privacy". Be strict: when in doubt, keep=false.\n'
        "Judge the story by what it is mainly about. keep=true only when a MAIN point of the story is one of these, about student or "
        "staff personal data:\n"
        "(a) a law, regulation, standard, official policy, contract term or research on rules for how that data may be collected, "
        "used, shared or protected;\n"
        "(b) a privacy statement, or a company's or school's own data-collection or data-sharing practice (not a security failure);\n"
        "(c) a lawsuit, court filing, ruling or regulator's investigation or enforcement action about how that data was collected, "
        "used, shared or protected.\n"
        "keep=false for a report of a breach, attack, leak or ransom demand: what was taken, who and how many were affected, notices "
        "to people, identity protection, police or regulators being told or not told, and breach notices filed with authorities. "
        "keep=false when privacy comes up only in the advice to the audience, in passing, or as one item in a list of subjects. "
        "A qualifying detail inside a story about something else does not count: for example an identity check mentioned in a "
        "product launch, a safety campaign that notes a tool was switched on without permission, or a technology policy that "
        "lists privacy among the things districts must address. "
        "keep=false for stories about children's safety or harmful content that are not about their personal data.\n"
        "When keep=true, `quote` is ONE sentence copied EXACTLY from the story that shows (a), (b) or (c), never the advice "
        "to the audience, and `note` is ONE factual sentence, at most 35 words, on what the story reported about it, using only "
        "the story: no opinion, no names of individuals, no URLs. When keep=false, leave `quote` and `note` empty. "
        f"{K12_PROMPT_RULE}"
    )


def check_privacy(anthropic_generate, raw, news):
    """
    The model's tags with each privacy tag confirmed against its whole story, or removed. A confirmed tag takes the checker's
    sentence and note, so both describe the privacy news and not a breach told beside it. If the check cannot run, the
    privacy tags are left off.
    """
    items = [(story, item) for story in (raw or {}).get("stories") or [] for item in story.get("tags") or []
             if item.get("kind") == "topic" and slugify(str(item.get("name") or "")) == PRIVACY_SLUG]
    if not items:
        return raw
    paragraphs, pending = [], {}
    for _story, item in items:
        found = next((p for p in news if quote_in_script(item.get("quote"), norm(p))), None)
        if found is None:
            continue
        if found not in paragraphs:
            paragraphs.append(found)
        pending.setdefault(paragraphs.index(found), []).append(item)
    approved = {}
    if paragraphs:
        try:
            listing = "\n\n".join(f"STORY {number}:\n{paragraph}" for number, paragraph in enumerate(paragraphs))
            text = anthropic_generate(system=build_privacy_prompt(), user_content=listing, tools=[], response_schema=PRIVACY_SCHEMA)
            for decision in json.loads(text).get("decisions") or []:
                number = decision.get("id")
                if decision.get("keep") and number in pending and quote_in_script(decision.get("quote"), norm(paragraphs[number])):
                    for item in pending[number]:
                        approved[id(item)] = dict(item, quote=decision["quote"], note=decision.get("note") or item.get("note"))
        except Exception:
            logger.warning("The privacy check failed; the episode gets no privacy tag.", exc_info=True)
    rejected = {id(item) for _story, item in items} - set(approved)
    if rejected:
        logger.info("Privacy check removed %d tag(s).", len(rejected))
    return {"stories": [dict(story, tags=[approved.get(id(item), item) for item in story.get("tags") or [] if id(item) not in rejected])
                        for story in (raw or {}).get("stories") or []]}


# ------------------------------------------------------------------ putting it together

_PRIORITY = {"topic": 0, "company": 1, "organization": 2, "place": 3}


def _sort_key(tag):
    place_rank = {"country": 0, "region": 1, "local": 2}.get(tag.get("level"), 2) if tag["kind"] == "place" else 0
    return (_PRIORITY[tag["kind"]], place_rank)


def extract_entities(anthropic_generate, show_name, episode_date, final_script, known=None, report=None):
    """The episode's tags. `known` maps names already in use to their kind (a bare list of names also works). `report`, when a dict,
    receives {'dropped': [...], 'scanned': [...], 'model': n} for the audit."""
    known = dict.fromkeys(known, "") if known and not isinstance(known, dict) else (known or {})
    script = spoken_script(final_script)
    if not script:
        raise ValueError("the script has no spoken text to tag")
    text = anthropic_generate(
        system=build_system_prompt(show_name),
        user_content=build_user_message(episode_date, script, list(known)),
        tools=[],
        response_schema=RESPONSE_SCHEMA,
    )
    dropped = []
    news = news_paragraphs(final_script, show_name)
    raw = check_privacy(anthropic_generate, json.loads(text), news)
    tags = flatten_and_verify(raw, script, known, dropped, news="\n\n".join(news))
    model_count = len(tags)

    named = []
    try:
        named = find_names(anthropic_generate, show_name, final_script, tags, known, dropped)
        tags += named
    except Exception:    # this pass only adds; a failure leaves the other tags as they are
        logger.warning("The names pass failed; companies or organizations may be missing.", exc_info=True)

    added = []
    try:
        candidates = gazetteer_candidates(script, tags, known)
        for kept in verify_candidates(anthropic_generate, candidates):
            tags.append(_tag(kept["name"], kept["kind"], kept["note"], slugify(kept["parent"]) if kept["parent"] else "",
                             kept["level"] if kept["kind"] == "place" else "", kept["sentence"]))
            added.append(kept["name"])
    except Exception:    # the scan only adds; a failure leaves the model's tags as they are
        logger.warning("The name scan failed; keeping the model's tags only.", exc_info=True)

    tags = apply_place_chain(tags)
    tags.sort(key=_sort_key)
    tags = tags[:MAX_ENTITIES]
    if not tags:
        raise ValueError("no usable tags")
    if isinstance(report, dict):
        report.update({"dropped": dropped, "named": [t["name"] for t in named], "scanned": added, "model": model_count})
    return tags


def sort_tags(tags):
    """Tags in the stored order: topics, then companies, organizations and places. Nothing is cut."""
    return sorted(tags, key=_sort_key)


def known_entity_kinds(episodes, exclude_id=None):
    """name -> kind for every tag already stored on the show's episodes, most used first."""
    counts, kinds = {}, {}
    for episode in episodes or []:
        if exclude_id and episode.get("id") == exclude_id:
            continue
        for entity in (episode.get("meta") or {}).get("ng_entities") or []:
            if isinstance(entity, dict) and entity.get("name"):
                counts[entity["name"]] = counts.get(entity["name"], 0) + 1
                kinds[entity["name"]] = entity.get("kind") or ""
    return {name: kinds[name] for name, _n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))}


def known_entity_names(episodes, exclude_id=None):
    return list(known_entity_kinds(episodes, exclude_id))


def ensure_entities(wp, anthropic_generate, show, episode_id, force=False):
    """Tags the episode if it has no tags yet (or force). Never raises; returns the stored tags or None."""
    try:
        episode = wp.get_episode(episode_id)
        meta = episode.get("meta", {}) or {}
        if "tags" in (meta.get("ng_edited_fields") or []):    # an editor's tags stay as they left them
            return meta.get("ng_entities") or []
        if meta.get("ng_entities") and not force:
            return meta["ng_entities"]
        if not meta.get("ng_script_final"):
            return None
        known = known_entity_kinds(wp.list_episodes_for_show(show["id"]), exclude_id=episode_id)
        entities = extract_entities(anthropic_generate, show["name"], meta.get("ng_episode_date", ""), meta["ng_script_final"], known)
        wp.update_episode_meta(episode_id, {"ng_entities": entities})
        logger.info("Tagged episode %s: %s", episode_id, ", ".join(e["name"] for e in entities))
        return entities
    except Exception:    # enrichment only: a failure must never hold up a publish
        logger.warning("Could not tag episode %s with topics; it publishes without them.", episode_id, exc_info=True)
        return None
