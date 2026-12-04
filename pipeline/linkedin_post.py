"""
What the pipeline posts to a show's LinkedIn page (2026-11-20). Pure functions only: no network, no WordPress.

The post's words come from linkedin_copy (a short reason to listen, written for each episode). If those cannot be written,
the earlier format is posted instead: the episode's show notes (without the "Stories & links" section and the sponsor
footer), opened with "Today in edtech:" and closed with an invitation to listen. Either way the link to the episode's page
is tagged so website analytics can tell LinkedIn visits apart, and is also attached as an article card (title, summary,
picture) because LinkedIn's API does not build a preview from a bare link in the text.

Hashtags close the post: the show's own tags (a setting on the show, for example education, edtech, K12) always come first, then
tags for the episode's topics, up to five in all. Each is written in LinkedIn's hashtag markup so it is a real, clickable hashtag.

LinkedIn's post text is a "little text format": a handful of characters (| { } @ [ ] ( ) < > # \\ * _ ~) mean mentions,
hashtags and formatting, and an unescaped one can cut the post off at that point. Every one is escaped with a backslash.
"""

import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from text_rules import apply_text_rules

INTRO = "Today in edtech:"
INVITATION = "Listen to today's episode:"

# LinkedIn's limit for a post's text is 3,000 characters.
COMMENTARY_LIMIT = 3000

_RESERVED = "\\|{}@[]()<>#*_~"
_STORIES_HEADER = re.compile(r"^\s*stories\s*(?:&|and)\s*links\b", re.IGNORECASE)
_PARAGRAPH = re.compile(r"<p\b[^>]*>(.*?)</p>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")


# LinkedIn recommends three to five hashtags; more reads as spam.
MAX_HASHTAGS = 5

# Extra hashtags for the episode's topics (the fixed topic list in entities.TOPICS, keyed by the topic's slug). A topic with no
# entry adds nothing. The show's own tags are never displaced by these.
# Funding has none: the topic covers grants too, so no investment tag fits all of it.
TOPIC_HASHTAGS = {
    "k-12-ai-policy": ["AI"],
    "cyberattacks": ["cybersecurity"],
    "student-data-privacy": ["dataprivacy"],
    "e-rate-program": ["ERate"],
    "edtech-mergers-and-acquisitions": ["MergersAndAcquisitions"],
    "edtech-stocks-and-earnings": ["stockmarket"],
    "student-online-safety": ["onlinesafety"],
}


class LinkedInPostError(RuntimeError):
    pass


# What marks a visit as coming from these posts, in the terms Google Analytics reads.
LINK_TAGS = {"utm_source": "linkedin", "utm_medium": "social", "utm_campaign": "daily_newscast"}


def tag_link(url):
    """The episode's address with the LinkedIn tags added (any other query is kept); '' stays ''."""
    if not url:
        return ""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in LINK_TAGS]
    return urlunsplit(parts._replace(query=urlencode(query + list(LINK_TAGS.items()))))


def _page_of(url):
    return (url or "").split("?", 1)[0].split("#", 1)[0].rstrip("/")


def sponsor_footer(sponsor):
    """
    The sponsor's line in LinkedIn's format, or '' when the show has none. `sponsor` is the show's setting:
    {"line": "Brought to you by @Edsby, the student success platform for K-12.", "name": "Edsby", "page_id": 2982655}.
    "@" + the page's name in the line becomes a real tag of that page (LinkedIn's mention markup, which wants the page's own
    name inside the brackets); with no page number or name saved, or when the line does not carry "@name", the line is
    posted as plain words (the @ kept) rather than risk a tag that points nowhere. K-12 gets its non-breaking hyphen.
    """
    sponsor = sponsor or {}
    line = apply_text_rules(" ".join(str(sponsor.get("line") or "").split()))
    if not line:
        return ""
    name = " ".join(str(sponsor.get("name") or "").split())
    try:
        page_id = int(sponsor.get("page_id") or 0)
    except (TypeError, ValueError):
        page_id = 0
    marker = "@" + name
    if not (name and page_id > 0 and marker in line):
        return escape_commentary(line)
    before, after = line.split(marker, 1)
    return escape_commentary(before) + f"@[{escape_commentary(name)}](urn:li:organization:{page_id})" + escape_commentary(after)


def format_commentary(text, hashtags=(), limit=COMMENTARY_LIMIT, footer=""):
    """A finished post (plain text) in LinkedIn's format, with the sponsor's line (already in LinkedIn's format) and then the hashtags after it."""
    hashtags = [word for word in (clean_hashtag(w) for w in hashtags or ()) if word]
    out = escape_commentary(text)
    if footer:
        out += "\n\n" + footer
    if hashtags:
        out += "\n\n" + " ".join(hashtag_markup(word) for word in hashtags)
    if len(out) > limit:
        raise LinkedInPostError(f"The post is {len(out)} characters; LinkedIn's limit is {limit}.")
    return out


def clean_hashtag(raw):
    """A hashtag's word: letters, digits and underscores only (no #, no hyphen: K-12 is K12), or '' when nothing is left."""
    return re.sub(r"[^A-Za-z0-9_]", "", str(raw or "").replace("\u2011", ""))[:30]


def choose_hashtags(base, entities, limit=MAX_HASHTAGS):
    """The show's own tags first (all of them, even past the limit), then tags for the episode's topics until the limit; no repeats (any case)."""
    chosen, seen = [], set()

    def add(word):
        word = clean_hashtag(word)
        if word and word.lower() not in seen:
            seen.add(word.lower())
            chosen.append(word)

    for word in base or []:
        add(word)
    for entity in entities or []:
        if len(chosen) >= limit:
            break
        if isinstance(entity, dict) and entity.get("kind") == "topic":
            for word in TOPIC_HASHTAGS.get(entity.get("slug"), []):
                if len(chosen) < limit:
                    add(word)
    return chosen


def hashtag_markup(word):
    return "{hashtag|\\#|" + word + "}"


def _plain(fragment):
    fragment = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.IGNORECASE)
    text = html.unescape(_TAG.sub("", fragment))
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


def notes_paragraphs(notes_html):
    """The show notes' story paragraphs as plain text, in order, stopping at the "Stories & links" header."""
    notes_html = notes_html or ""
    found = _PARAGRAPH.findall(notes_html)
    out = []
    if found:
        for fragment in found:
            text = _plain(fragment)
            if _STORIES_HEADER.match(text):
                break
            if text:
                out.append(text)
        return out
    # Notes without paragraph tags (hand-edited): split on blank lines and cut at the header the same way.
    for block in re.split(r"\n\s*\n", re.sub(r"<br\s*/?>", "\n", notes_html, flags=re.IGNORECASE)):
        text = _plain(block)
        if _STORIES_HEADER.match(text):
            break
        if text:
            out.append(text)
    return out


def escape_commentary(text):
    return "".join("\\" + ch if ch in _RESERVED else ch for ch in text)


def build_commentary(paragraphs, url, hashtags=(), intro=INTRO, invitation=INVITATION, limit=COMMENTARY_LIMIT, footer=""):
    """
    The post text. Whole paragraphs are dropped from the end, never cut mid-sentence, until it fits the limit; the opening
    line, the closing link and the hashtags are always kept. Raises if not even one paragraph fits.
    """
    hashtags = [word for word in (clean_hashtag(w) for w in hashtags or ()) if word]
    if not url:
        raise LinkedInPostError("The episode has no website page address to link to.")
    if not paragraphs:
        raise LinkedInPostError("The episode's show notes have no story paragraphs to post.")

    def assemble(chosen):
        body = "\n\n".join(escape_commentary(p) for p in chosen)
        tags = "\n\n" + " ".join(hashtag_markup(word) for word in hashtags) if hashtags else ""
        sponsor = "\n\n" + footer if footer else ""
        return f"{escape_commentary(intro)}\n\n{body}\n\n{escape_commentary(invitation)}\n{escape_commentary(url)}{sponsor}{tags}"

    chosen = list(paragraphs)
    while len(chosen) > 1 and len(assemble(chosen)) > limit:
        chosen.pop()
    text = assemble(chosen)
    if len(text) > limit:
        raise LinkedInPostError("The first show-notes paragraph alone is too long for a LinkedIn post.")
    return text


def author_urn(page_id):
    return f"urn:li:organization:{int(page_id)}"


def post_payload(author, commentary, url, title, description, thumbnail_urn=None):
    """The body for POST /rest/posts: a public post on the page's feed with the episode page attached as an article card."""
    article = {"source": url, "title": title or "", "description": description or ""}
    if thumbnail_urn:
        article["thumbnail"] = thumbnail_urn
    return {
        "author": author,
        "commentary": commentary,
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"article": article},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }


def post_mentions_episode(post, url):
    """True when a listed post is the one made for this episode page (its card points at the page, or its text names it)."""
    page = _page_of(url)
    if not page:
        return False
    source = (((post.get("content") or {}).get("article")) or {}).get("source") or ""
    if _page_of(source) == page:      # whatever tags the link carries
        return True
    return page in (post.get("commentary") or "").replace("\\", "")
