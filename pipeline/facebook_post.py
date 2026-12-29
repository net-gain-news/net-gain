"""
What the pipeline posts to a show's Facebook Page (2026-12-29). Pure functions only: no network, no WordPress.

The words are the LinkedIn post's, as plain text, so the two read alike: Facebook takes hashtags as typed and has no tag
markup of this kind, so "@Sponsor" is written as the sponsor's name. The link is tagged so website analytics can tell
Facebook visits apart, and is also sent as the post's link: Facebook builds the card (picture and title) from the episode page.
"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# What marks a visit as coming from these posts, in the terms Google Analytics reads.
LINK_TAGS = {"utm_source": "facebook", "utm_medium": "social", "utm_campaign": "daily_newscast"}


class FacebookPostError(RuntimeError):
    pass


def tag_link(url):
    """The episode's address with the Facebook tags added (any other query is kept); '' stays ''."""
    if not url:
        return ""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith("utm_")]
    return urlunsplit(parts._replace(query=urlencode(query + list(LINK_TAGS.items()))))


def _page_of(url):
    return (url or "").split("?", 1)[0].split("#", 1)[0].rstrip("/")


def message_from_wording(wording, permalink, sponsor_name=""):
    """The post's text from the plain LinkedIn wording: the episode link carries Facebook's tags and no '@' is left on the sponsor."""
    text = (wording or "").strip()
    if not text:
        raise FacebookPostError("The post has no wording.")
    page = _page_of(permalink)
    if not page:
        raise FacebookPostError("The episode has no website page address to link to.")
    link = tag_link(permalink)
    text = re.sub(re.escape(page) + r"/?(?:\?\S*)?(?=\s|$)", lambda match: link, text)
    name = " ".join(str(sponsor_name or "").split())
    if name:
        text = text.replace("@" + name, name)
    return text


def post_mentions_episode(post, url):
    """True when a listed post is the one made for this episode page (its card points at the page, or its text names it)."""
    page = _page_of(url)
    if not page:
        return False
    for attachment in ((post.get("attachments") or {}).get("data")) or []:
        if _page_of(attachment.get("unshimmed_url")) == page:
            return True
    return bool(re.search(re.escape(page) + r"/?(?![\w-])", post.get("message") or ""))
