"""
House text rules applied to everything AI-generated (headlines, scripts, show notes, descriptions,
episode graphics) - one place, so no generator can forget one.

K-12 (operator rule, 2026-10-07): wherever the term K-12 is generated it must use a NON-BREAKING
hyphen (U+2011) between the K and the 12, so it can never be split across two lines. The rule is
enforced in code, not left to the prompts: anthropic_client.generate() runs every response through
apply_text_rules(), and every generator prompt also states the rule (K12_PROMPT_RULE).

Retired tickers (operator, 2026-12-28): a company taken private stops trading under its symbol, but a model may still write
it. Companies move between public and private more than once, so nothing here is permanent or built in: each show keeps a
list of symbols that are not trading at present (Show settings), and only those exact symbols are removed - "($PWSC)",
"$PWSC", or a list entry that is only the ticker. A company that lists again under a new symbol is written normally; if it
returns under the old one, its line is deleted from the list.

What is deliberately left alone:
  * URLs - an href or link rewritten with a different character would stop working;
  * machine-facing and search-result fields, such as YouTube tags and the AIOSEO title and
    description (operator, 2026-10-10: searchers type an ordinary hyphen), where metadata_generation
    restores ordinary hyphens with machine_safe();
  * WordPress URL slugs, which the plugin builds with ordinary hyphens (see the sanitize_title
    filter in net-gain-studio.php).
Text the host types into a script by hand is not "AI-generated" and is not changed here.
"""

import re

NB_HYPHEN = "‑"

# Dash-like characters a model might produce between K and 12 (hyphen-minus, hyphen, non-breaking
# hyphen, figure dash, en dash, em dash, minus sign). PreK-12 counts too. The first alternative swallows
# URLs whole so they pass through untouched.
_URL_OR_K12 = re.compile(
    r"(?P<url>https?://[^\s\"'<>]+)"
    r"|(?<![A-Za-z0-9])(?P<k>(?:[Pp]re)?[Kk])[-‐‑‒–—−](?=12(?![0-9]))"
)

K12_PROMPT_RULE = (
    "K-12 SPELLING: whenever you write the term K-12, put a NON-BREAKING hyphen (the character U+2011, "
    f"as in K{NB_HYPHEN}12) between the K and the 12 - never an ordinary hyphen or an en dash - so the "
    "term can never break across two lines. Use ordinary hyphens everywhere else."
)


_TICKER_LINE = re.compile(r"^\s*\$?([A-Z][A-Z0-9.]{0,9})(?:\s+(.*?))?\s*$")
_retired = {"tickers": {}, "patterns": ()}     # the show being worked on; set_retired_tickers() replaces it


def set_retired_tickers(listing):
    """The show's list, one "SYMBOL Company name" per line (the name is optional). Replaces whatever was set before."""
    tickers = {}
    for line in (listing or "").splitlines():
        match = _TICKER_LINE.match(line)
        if match:
            tickers[match.group(1)] = (match.group(2) or "").strip()
    patterns = ()
    if tickers:
        symbol = "(?:" + "|".join(re.escape(t) for t in sorted(tickers, key=len, reverse=True)) + ")"
        patterns = (
            re.compile(rf"[ \t\u00a0]*\(\s*(?:(?:NYSE|NASDAQ|Nasdaq)\s*:\s*)?\$?{symbol}\s*\)"),   # "PowerSchool ($PWSC)"
            re.compile(rf'"\$?{symbol}"\s*,\s*|,\s*"\$?{symbol}"|"\$?{symbol}"(?=\s*\])'),       # an entry in a tag list
            re.compile(rf"[ \t\u00a0]*\${symbol}(?![A-Za-z0-9]|\.[A-Za-z0-9])"),
        )
    _retired.update(tickers=tickers, patterns=patterns)


def retired_ticker_prompt_rule():
    """The same list for a prompt ("" when it is empty)."""
    if not _retired["tickers"]:
        return ""
    listed = ", ".join(f"${t} ({name})" if name else f"${t}" for t, name in _retired["tickers"].items())
    return (
        f"RETIRED TICKERS: these symbols are not trading at present, so never write them: {listed}. Companies move "
        "between public and private: if your sources show one has listed again under a different symbol, use the new one."
    )


def apply_text_rules(text):
    """Return text with every K-12 spelled with the non-breaking hyphen (URLs untouched) and retired tickers removed."""
    if not text:
        return text
    for pattern in _retired["patterns"]:
        text = pattern.sub("", text)

    def replace(match):
        if match.group("url"):
            return match.group("url")
        return match.group("k") + NB_HYPHEN

    return _URL_OR_K12.sub(replace, text)


def machine_safe(text):
    """Ordinary hyphens again, for fields that are identifiers or search keys rather than read text."""
    return text.replace(NB_HYPHEN, "-") if text else text
