import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import youtube_retrofit as rt

HOOK = "Waterbury Public Schools confirms a ransomware attempt reached 1,500 of its 3,500 staff accounts."
GOOD = {
    "youtube_title": "Waterbury Schools Confirm Ransomware Attempt Hits 1,500 Accounts",
    "youtube_description": HOOK + "\n\nALSO TODAY\n• Google: a rally over AI search in school accounts",
    "youtube_tags": ["Waterbury Public Schools", "ransomware", "Connecticut", "school cybersecurity", "Google", "K-12 AI policy"],
}
SHOW = {"name": "Net Gain Edtech", "youtube_description_boilerplate": "FOOTER", "youtube_hashtags": ["EdTechNews", "K12"]}
META = {
    "ng_meta_youtube_title": "Old Title About Waterbury and Google",
    "ng_meta_youtube_description": "Old description of the whole episode, one paragraph, with plenty of detail in it.",
    "ng_url_website": "https://netgain.news/edtech/x/",
    "ng_entities": [],
}
CURRENT = {
    "title": "Old Title About Waterbury and Google",
    "description": "Old description of the whole episode, one paragraph, with plenty of detail in it.\n\nFull show notes...",
    "tags": ["a"], "categoryId": "25",
}


class HandEditTests(unittest.TestCase):
    def test_an_untouched_video_is_not_flagged(self):
        self.assertFalse(rt.was_edited_by_hand(CURRENT, META))

    def test_a_changed_title_is_flagged(self):
        self.assertTrue(rt.was_edited_by_hand(dict(CURRENT, title="Something an editor wrote"), META))

    def test_a_changed_description_is_flagged(self):
        self.assertTrue(rt.was_edited_by_hand(dict(CURRENT, description="Totally different text written by hand."), META))

    def test_the_house_hyphen_is_not_a_difference(self):
        meta = dict(META, ng_meta_youtube_title="K‑12 AI Rules Arrive")
        self.assertFalse(rt.was_edited_by_hand(dict(CURRENT, title="K-12 AI Rules Arrive"), meta))


class PlanTests(unittest.TestCase):
    def _plan(self, generated=GOOD, current=CURRENT, failures=()):
        with patch.object(rt, "evaluate_youtube_checklist", return_value=list(failures)):
            return rt.plan_for(current, META, SHOW, generated, b"img")

    def test_good_new_copy_is_planned_with_link_footer_and_hashtags(self):
        plan = self._plan()
        self.assertEqual(plan["title"], GOOD["youtube_title"])
        self.assertIn("Full show notes and transcript: https://netgain.news/edtech/x/", plan["description"])
        self.assertTrue(plan["description"].startswith(HOOK))
        self.assertTrue(plan["description"].endswith("#EdTechNews #K12"))
        self.assertIn("FOOTER", plan["description"])

    def test_a_missing_video_is_skipped(self):
        self.assertIn("not found", self._plan(current=None)["skip"])

    def test_a_hand_edited_video_is_skipped_and_never_generated_over(self):
        self.assertIn("edited by hand", self._plan(current=dict(CURRENT, title="By hand"))["skip"])

    def test_copy_that_breaks_a_rule_is_skipped(self):
        self.assertIn("breaks a rule", self._plan(generated=dict(GOOD, youtube_title="x" * 90))["skip"])

    def test_a_failed_checklist_is_skipped(self):
        self.assertIn("checklist", self._plan(failures=["Title is empty."])["skip"])


class ChooseTests(unittest.TestCase):
    def _eps(self):
        return [{"id": i, "meta": {"ng_youtube_video_id": f"v{i}" if i != 3 else ""}} for i in range(1, 6)]

    def test_top_n_by_views_and_episodes_without_a_video_are_ignored(self):
        got = rt.choose_episodes(self._eps(), {"v1": 5, "v2": 50, "v4": 7, "v5": 1}, top=2)
        self.assertEqual([e["id"] for e, _ in got], [2, 4])

    def test_named_episodes_only(self):
        got = rt.choose_episodes(self._eps(), {"v1": 5, "v2": 50}, top=1, only=[1, 5, 3])
        self.assertEqual(sorted(e["id"] for e, _ in got), [1, 5])


class ApplyTests(unittest.TestCase):
    def test_backs_up_then_sends_then_reads_back(self):
        plan = {"title": "New", "description": "D", "tags": ["t"]}
        with tempfile.TemporaryDirectory() as d, patch.object(rt, "yt") as yt:
            yt.get_video_snippet.return_value = {"title": "New"}
            path = os.path.join(d, "b.json")
            rt.apply_plan(Mock(), "vid", CURRENT, plan, path, sleep=lambda s: None)
            self.assertEqual(json.load(open(path))["old_snippet"]["title"], CURRENT["title"])
            sent = yt.update_video_snippet.call_args[0][2]
            self.assertEqual((sent["title"], sent["categoryId"]), ("New", "25"))

    def test_a_title_that_never_shows_raises(self):
        plan = {"title": "New", "description": "D", "tags": ["t"]}
        with tempfile.TemporaryDirectory() as d, patch.object(rt, "yt") as yt:
            yt.get_video_snippet.return_value = {"title": "Old"}
            with self.assertRaises(RuntimeError):
                rt.apply_plan(Mock(), "vid", CURRENT, plan, os.path.join(d, "b.json"), sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
