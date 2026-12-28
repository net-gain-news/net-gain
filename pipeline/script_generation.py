"""
Script generation business logic (SPEC.md Section 5): guidelines + recent
reviewed-final scripts as literal context, fed to Claude alongside a request
to source today's real stories via web search and write today's script.

Recent episodes serve two distinct purposes in that context (Section 5.1):
duplicate-story suppression (every episode with a final script, always) and
editorial-preference learning (a strict subset - only episodes where the
host's edit was substantial enough to carry a real signal about what they
actually wanted instead of the draft).
"""

import re

from edtech_index import snapshot_label as show_snapshot_label
from text_rules import K12_PROMPT_RULE, retired_ticker_prompt_rule


def strip_html(html):
    """
    Guidelines are a rich-HTML WordPress page meant for humans (SPEC.md
    Section 3.2) - stripped to plain text here purely for cleaner prompt
    tokens, not for display.
    """
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def filter_recent_episodes_for_context(episodes, lookback_days, before_date):
    """
    From a show's episode list (as returned by WPClient.list_episodes_for_show,
    newest first), returns (date, final_script, draft_or_none) triples for
    episodes with a non-empty ng_script_final, dated strictly before
    `before_date` (a "YYYY-MM-DD" string) and within the lookback window -
    oldest first, so the prompt reads as a natural day-by-day recap.

    draft_or_none carries the original AI draft only when script_reviewed was
    NOT flagged "degraded" - that flag is the existing near-identical-edit
    signal (class-admin-actions.php's similar_text() check, Section 5.2), so
    relying on it directly avoids re-implementing a second, cruder similarity
    check here. A near-identical draft/final pair has no editorial-preference
    signal to teach and would just add prompt noise.
    """
    cutoff = _days_before(before_date, lookback_days)
    matches = []
    for episode in episodes:
        meta = episode.get("meta", {})
        date = meta.get("ng_episode_date", "")
        final = meta.get("ng_script_final", "")
        if not final or not (cutoff <= date < before_date):
            continue

        draft = meta.get("ng_script_draft", "")
        reviewed_status = (meta.get("ng_step_status") or {}).get("script_reviewed", {}).get("status")
        draft_for_context = draft if (draft and reviewed_status != "degraded") else None
        matches.append((date, final, draft_for_context))

    matches.sort(key=lambda triple: triple[0])
    return matches


def _days_before(date_str, days):
    from datetime import date, timedelta

    y, m, d = (int(part) for part in date_str.split("-"))
    return (date(y, m, d) - timedelta(days=days)).isoformat()


def build_system_prompt(guidelines_text, show_name, snapshot_label):
    return (
        f"You are the scriptwriter for \"{show_name}\", a daily audio newscast. "
        "This show's actual subject matter, tone, and format are defined entirely "
        "by its editorial guidelines below - they are the sole source of truth for "
        "what this show is, not any assumption about genre. Follow them exactly:\n\n"
        f"{guidelines_text}\n\n"
        "House rules for every episode:\n"
        "- Use the web_search tool to find today's real, verifiable stories "
        "relevant to this show's focus. Never invent or hallucinate a story.\n"
        "- A story is only as fresh as its actual newest verifiable fact, not "
        "whatever procedural or scheduling follow-up happens to reference it. "
        "If the only new-development angle on an old incident is a narrow "
        "process update (a board discussing options, a district recovery "
        "timeline, a budget line), lead with and frame the story around that "
        "specific update - never re-narrate the older underlying incident "
        "itself as though it just happened. When choosing between a narrower "
        "story with a genuinely fresh, standalone hook and a bigger one wrapped "
        "in a thin new-development angle on weeks-old news, prefer the fresher "
        "one.\n"
        "- Write natural spoken-word script text meant to be read aloud, not an "
        "article - no headers, bullet points, or markdown formatting.\n"
        "- Do not repeat a story already covered in the recent-episodes context "
        "you're given, even if it's still developing.\n"
        "- The recent-episode recap you're given exists to avoid repeating stories and "
        "to learn this show's editorial preferences - it is not a source for "
        "today's content. Do not carry forward a specific company, statistic, or "
        "market-commentary example from a recent episode into today's script "
        "unless it is independently, freshly verified as still relevant today.\n"
        "- Do not default to mentioning a company merely because it appeared in "
        "a recent episode or is generally well-known. Only name a previously "
        "mentioned company in today's market commentary if it has genuine, "
        "current news dated today or a same-day stock price move meeting the "
        "thresholds above.\n"
        "- Where a recent episode shows your own original draft alongside the "
        "host's actual final version, that pairing is deliberate: the final "
        "reflects the host's real editorial judgment overriding your draft. "
        "Compare them and carry forward whatever changes the edit reveals - "
        "don't repeat the same issues today that were corrected there.\n"
        "- Stock markets now trade nearly around the clock. Never say that a market, "
        "an index or a share price \"closed\", and never refer to a \"market close\" "
        "or \"closing\" price. Report a move as the day's move (rose, fell, gained, "
        f"lost), and where a time is needed say \"as of {snapshot_label}\".\n"
        f"- {K12_PROMPT_RULE}\n"
        + (f"- {retired_ticker_prompt_rule()}\n" if retired_ticker_prompt_rule() else "")
        + "- You are drafting from published sources and have contacted nobody. Never write that this show, \"we\" or "
        "\"I\" asked, contacted, heard from, received or confirmed anything, or that anyone did not respond to us. When "
        "reporting that a source sought comment or got no reply, name the outlet that did.\n"
        "- In the list of story links after the script, write each story's caption yourself as a short headline that "
        "states the news. Never use the source's own page title, forum thread title or social post as a caption.\n"
        "- Output only the finished script text - no preamble, no notes to the "
        "editor, no commentary about your process."
    )


def build_index_summary(index_snapshot, index_last_refresh_date, episode_date, snapshot_label):
    """
    Formats a show's index snapshot (edtech_index.py's own shape, as stored
    in ng_index_snapshot) as short plain prose - deliberately never a table
    and never the full constituent list or its position weights, only the
    movers that actually clear the show's own guideline thresholds (a single
    company >10%, or a move shifting the total index >1%). The guidelines
    document already states that rule; this just gives the model real
    numbers to check it against instead of guessing from memory.

    Returns None (section omitted entirely) if there's no snapshot, or its
    last-refresh date isn't episode_date - a snapshot from a prior day must
    never be handed to the model as if it were today's, given script
    generation's target_time can run close to the show's daily market snapshot.
    """
    if not index_snapshot or index_last_refresh_date != episode_date:
        return None

    total = index_snapshot.get("total_index_value")
    daily_pct = index_snapshot.get("daily_change_percent")
    if total is None or daily_pct is None:
        return None

    direction = "up" if daily_pct >= 0 else "down"
    constituents = index_snapshot.get("constituents") or []
    movers = sorted(
        (
            c for c in constituents
            if c.get("day_change_percent") is not None and abs(c["day_change_percent"]) > 10
        ),
        key=lambda c: abs(c["day_change_percent"]),
        reverse=True,
    )

    if movers:
        mover_text = ", ".join(
            f"{c['company']} ({c['ticker']}), "
            f"{'+' if c['day_change_percent'] >= 0 else ''}{c['day_change_percent']:.1f}%"
            for c in movers
        )
        move_summary = f"Notable move{'s' if len(movers) > 1 else ''}: {mover_text}."
    elif abs(daily_pct) > 1:
        move_summary = (
            "No single constituent moved more than 10%, but the day's overall "
            "move shifted the total index by more than 1%."
        )
    else:
        move_summary = (
            "No constituent moved more than 10% individually, and no move "
            "shifted the total index by more than 1%."
        )

    return (
        f"As of {snapshot_label} today the index stood at ${total:,.2f}, {direction} {abs(daily_pct):.1f}% "
        f"on the day. {move_summary}"
    )


def build_user_message(episode_date, recent_context, index_summary=None):
    if recent_context:
        entries = []
        for date, final, draft in recent_context:
            if draft:
                entries.append(
                    f"[{date}]\nYour original draft:\n{draft}\n\n"
                    f"The host's actual final, as broadcast:\n{final}"
                )
            else:
                entries.append(f"[{date}]\n{final}")
        recap = "\n\n---\n\n".join(entries)
        context_block = (
            "Here are this show's most recent reviewed, final scripts, oldest "
            "first, for continuity and to avoid repeating stories. Some entries "
            "also show your own original draft alongside the host's final - "
            f"see the house rules above for what to do with those:\n\n{recap}\n\n"
        )
    else:
        context_block = "This is this show's first episode - there is no prior-episode context yet.\n\n"

    if index_summary:
        index_block = (
            "Today's real index data - use these exact figures, and do not "
            "substitute any other numbers, companies, or tickers. This is reference "
            "data for your own judgment, not spoken-word script text - write the "
            "markets paragraph in your own natural phrasing per the guidelines above; "
            "never read this sentence aloud or lift its wording into the script "
            f"verbatim or near-verbatim: {index_summary}\n\n"
        )
    else:
        index_block = ""

    return (
        f"Today's date is {episode_date}.\n\n"
        f"{index_block}"
        f"{context_block}"
        "Write today's script now."
    )


def generate_script_for_show(anthropic_generate, show, episode_date, recent_episodes):
    # guidelines_html comes pre-resolved on the show object itself (the
    # ng_guidelines_html REST field, computed server-side) rather than a
    # separate wp.get_page_content() fetch - that generic core route 403s
    # once the guidelines page is post_status=private (2026-09-25 incident).
    guidelines_html = show.get("guidelines_html", "")
    guidelines_text = strip_html(guidelines_html) if guidelines_html else (
        "No guidelines have been written for this show yet - use general good "
        "editorial judgment for a daily newscast. Do not assume any particular "
        "tone, genre, or subject matter until guidelines are written."
    )

    recent_context = filter_recent_episodes_for_context(
        recent_episodes, show.get("lookback_days", 30), episode_date
    )

    label = show_snapshot_label(show)
    index_summary = build_index_summary(
        show.get("index_snapshot"), show.get("index_last_refresh_date"), episode_date, label
    )

    system_prompt = build_system_prompt(guidelines_text, show["name"], label)
    user_message = build_user_message(episode_date, recent_context, index_summary)

    # High effort, not the default "low" - explicit human-operator request
    # (2026-09-12) for genuine research/writing quality on the actual
    # newscast content, not just the fastest passable answer.
    return anthropic_generate(system=system_prompt, user_content=user_message, effort="high")
