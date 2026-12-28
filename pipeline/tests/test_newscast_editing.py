"""The page's words as fields, editors' changes sent on, and the plain fallback headline (2026-12-28)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import metadata_generation
import newscast_updates
import page_content
import site_cache
import tick

SCRIPT = """Welcome to Net Gain Edtech. Making news today: alpha raises money, and beta cuts staff.

Alpha raised ten million dollars for its reading platform.

Beta cut forty staff. A Beta spokesperson confirmed the cuts to us after we asked.

Markets rose, and the Net Gain Edtech Index gained two percent.

What to watch for tomorrow: the board meets.

That's Net Gain Edtech for today.

**Show notes - story names and links:**

1. "Alpha raises money" \u2014 https://a.example/x
"""


def plan(**over):
    story = lambda p, c, name="", evidence="", sentence="": {
        "paragraphs": p, "captions": c, "name": name, "reporting_evidence": evidence, "reporting_sentence": sentence}
    out = {
        "greeting": 0,
        "stories": [story([1], [1]), story([2], [], "Beta confirms staff cuts",
                                           "A Beta spokesperson confirmed the cuts to us after we asked.",
                                           "We asked, and a Beta spokesperson confirmed the cuts.")],
        "markets": [3], "markets_captions": [], "watch": [4], "watch_captions": [], "signoff": [5], "closing": [],
    }
    out.update(over)
    return out


class PageContentTests(unittest.TestCase):
    def test_paragraphs_stop_at_the_link_lines(self):
        paragraphs = page_content.body_paragraphs(SCRIPT)
        self.assertEqual(len(paragraphs), 6)
        self.assertTrue(paragraphs[-1].startswith("That's Net Gain"))

    def test_body_text_is_copied_from_the_script(self):
        content = page_content.build_page_content(lambda **kw: json.dumps(plan()), SCRIPT)
        self.assertEqual(content["stories"][0], {"name": "Alpha raises money", "urls": ["https://a.example/x"],
                                                 "text": "Alpha raised ten million dollars for its reading platform.",
                                                 "reporting": ""})
        self.assertEqual(content["stories"][1]["name"], "Beta confirms staff cuts")
        self.assertEqual(content["stories"][1]["urls"], [])
        self.assertEqual(content["stories"][1]["reporting"],
                         "Original reporting by Net Gain News. We asked, and a Beta spokesperson confirmed the cuts.")
        self.assertEqual(content["watch"]["text"], "The board meets.")
        self.assertEqual(content["summary"], "Alpha raises money, and beta cuts staff.")

    def test_a_reporting_claim_must_be_in_the_script_and_about_net_gain(self):
        text = "Beta cut staff, Reuters reported. Beta did not respond to Reuters."
        for evidence in ("Beta told us", "Beta did not respond to Reuters."):
            story = {"reporting_evidence": evidence, "reporting_sentence": "We asked."}
            self.assertEqual(page_content.reporting_line(story, text), "")

    def test_a_heading_written_for_a_thread_title_replaces_the_caption(self):
        answer = plan()
        answer["stories"][0].update(name="Alpha raises ten million dollars", caption_states_news=False)
        content = page_content.build_page_content(lambda **kw: json.dumps(answer), SCRIPT)
        self.assertEqual(content["stories"][0]["name"], "Alpha raises ten million dollars")
        self.assertEqual(content["stories"][0]["urls"], ["https://a.example/x"])

    def test_an_unanswered_request_in_the_newscasts_own_voice_counts(self):
        text = "Beta cut staff. The company did not respond to a request for acknowledgement or comment."
        story = {"reporting_evidence": "The company did not respond to a request for acknowledgement or comment.",
                 "reporting_sentence": "Beta did not respond to our request for comment."}
        self.assertTrue(page_content.reporting_line(story, text).startswith(page_content.LEAD))
        story["reporting_evidence"] = text = "Beta did not respond to a request for comment from The Verge."
        self.assertEqual(page_content.reporting_line(story, text), "")

    def test_a_plan_that_loses_a_paragraph_is_refused(self):
        self.assertTrue(page_content.problems(plan(signoff=[]), 6))
        self.assertIsNone(page_content.build_page_content(lambda **kw: json.dumps(plan(signoff=[])), SCRIPT))


class LinkedInTextTests(unittest.TestCase):
    SPONSOR = {"name": "Edsby", "page_id": 2982655}

    def test_editors_text_becomes_real_hashtags_and_a_sponsor_tag(self):
        out = newscast_updates.commentary_from_plain("Costs (up) 5% #K12 #ed_tech\n\nBy @Edsby.", self.SPONSOR)
        self.assertIn("\\(up\\)", out)
        self.assertIn("{hashtag|\\#|K12}", out)
        self.assertIn("@[Edsby](urn:li:organization:2982655)", out)

    def test_round_trip(self):
        plain = "Today: a [thing] *happened*.\n\n#education #K12\n\nBy @Edsby."
        self.assertEqual(newscast_updates.plain_from_commentary(newscast_updates.commentary_from_plain(plain, self.SPONSOR)), plain)

    def test_a_hash_inside_a_web_address_is_not_a_hashtag(self):
        out = newscast_updates.commentary_from_plain("See https://x.example/a#b")
        self.assertNotIn("{hashtag", out)


class ClipAndSnippetTests(unittest.TestCase):
    def test_only_the_changed_fields_of_the_named_clip(self):
        meta = {"ng_youtube_clips": json.dumps([{"video_id": "v1", "title": "T", "description": "D", "tags": ["a"]}, {"video_id": "v2"}])}
        self.assertEqual(newscast_updates.clip_changes(meta, ["v1:title"]), {"v1": ({"title": "T"}, False)})

    def test_snippet_keeps_what_youtube_holds(self):
        current = {"title": "Old", "description": "Hand edited in Studio", "tags": ["x"], "categoryId": "25", "defaultLanguage": "en"}
        snippet = newscast_updates._snippet(current, {"title": "New"})
        self.assertEqual(snippet["description"], "Hand edited in Studio")
        self.assertEqual(snippet["title"], "New")


class PendingUpdateTests(unittest.TestCase):
    def test_each_destination_is_reported_and_a_failure_does_not_stop_the_rest(self):
        wp = mock.Mock()
        wp.get_episode.return_value = {"meta": {}}
        show = {"id": 1, "name": "S", "pending_updates": [{"id": 9, "pushes": {
            "youtube": {"fields": ["title"], "seq": 2, "attempts": 0},
            "linkedin": {"fields": ["text"], "seq": 1, "attempts": 0},
        }}]}
        linkedin = mock.Mock()
        linkedin.update_commentary.side_effect = None
        wp.get_episode.return_value = {"meta": {"ng_linkedin_post_urn": "urn:li:share:1", "ng_linkedin_text": "hi"}}
        tick.process_pending_updates(wp, None, None, linkedin, {}, show)
        reports = {c.args[1]: c.args[3] for c in wp.report_update.call_args_list}
        self.assertEqual(reports, {"youtube": False, "linkedin": True})
        linkedin.update_commentary.assert_called_once_with("urn:li:share:1", "hi")


class PictureRequestTests(unittest.TestCase):
    def test_a_request_for_one_day_does_not_redraw_another(self):
        show = {"pending_actions": [{"action": "generate_images", "status": "pending", "force": True, "episode_date": "2026-12-01"}]}
        done = {"audio_received": {"status": "done"}, "images_rendered": {"status": "done"}}
        self.assertFalse(tick.images_due(show, {"episode_date": "2026-12-02", "step_status": done})[0])
        self.assertTrue(tick.images_due(show, {"episode_date": "2026-12-01", "step_status": done})[0])


class FallbackHeadlineTests(unittest.TestCase):
    def test_plain_titles_come_from_the_script(self):
        out = metadata_generation.fallback_metadata("Net Gain Edtech", "2026-12-28", SCRIPT, "why")
        self.assertEqual(out["captivate_title"], "Alpha raises money")
        self.assertEqual(out["website_excerpt"], "Alpha raises money, and beta cuts staff")
        self.assertIn("https://a.example/x", out["captivate_notes"])
        self.assertEqual(out["fallback_reason"], "why")



class SiteCacheTests(unittest.TestCase):
    def test_copies_are_cleared_once_per_change_and_a_failure_is_tried_again(self):
        path = Path(tempfile.mkdtemp()) / "stamp"
        ok = mock.Mock(return_value=mock.Mock(returncode=0, stdout='{"result":{"status": 1}}'))
        bad = mock.Mock(return_value=mock.Mock(returncode=1, stdout=""))
        shows = [{"site_changed_at": "100.5"}]
        self.assertFalse(site_cache.purge_if_changed(shows, path, bad))
        self.assertTrue(site_cache.purge_if_changed(shows, path, ok))
        self.assertFalse(site_cache.purge_if_changed(shows, path, ok))
        self.assertFalse(site_cache.purge_if_changed([{}], path, ok))
        self.assertEqual(ok.call_count, 1)


if __name__ == "__main__":
    unittest.main()
