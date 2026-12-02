import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from youtube_copy import (
    assemble_description, first_sentence, hashtag_line, split_description, tidy_description, youtube_copy_problems,
)

HOOK = "Waterbury Public Schools confirms a ransomware attempt reached 1,500 of its 3,500 staff accounts."
ALSO = "ALSO TODAY\n• Google: employees and parents rally over AI search in school accounts\n• Oak National Academy: shelves an AI-coded lesson feature"


def good(**over):
    meta = {
        "youtube_title": "Waterbury Schools Confirm Ransomware Attempt Hits 1,500 Accounts",
        "youtube_description": HOOK + " Multiple agencies are investigating.\n\n" + ALSO,
        "youtube_tags": ["Waterbury Public Schools", "ransomware", "Connecticut", "school cybersecurity", "Google", "Oak National Academy"],
    }
    meta.update(over)
    return meta


class ProblemTests(unittest.TestCase):
    def test_good_copy_has_no_problems(self):
        self.assertEqual(youtube_copy_problems(good()), {})

    def test_a_single_paragraph_description_is_fine(self):
        self.assertEqual(youtube_copy_problems(good(youtube_description=HOOK)), {})

    def test_a_title_over_seventy_characters(self):
        self.assertIn("youtube_title", youtube_copy_problems(good(youtube_title="x" * 71)))
        self.assertEqual(youtube_copy_problems(good(youtube_title="x" * 70)), {})

    def test_a_first_sentence_over_the_hook_limit(self):
        long = "Waterbury Public Schools " + "confirms " * 20 + "an attack."
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=long)))

    def test_only_the_first_sentence_is_held_to_the_limit(self):
        two = HOOK + " " + "Also a second sentence that carries on for quite a while longer than the hook limit allows it to, really."
        self.assertEqual(youtube_copy_problems(good(youtube_description=two)), {})

    def test_a_second_part_must_start_with_also_today(self):
        bad = HOOK + "\n\nMore news:\n• Google: a rally"
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=bad)))

    def test_lines_under_also_today_must_be_bullets(self):
        bad = HOOK + "\n\nALSO TODAY\nGoogle: a rally"
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=bad)))

    def test_also_today_with_nothing_under_it(self):
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=HOOK + "\n\nALSO TODAY")))

    def test_a_ticker_must_follow_the_company_name_not_a_full_stop(self):
        good_ticker = "Coursera ($COUR) stock craters 25% today after a guidance cut."
        stray = good_ticker.replace("Coursera ($COUR)", "Coursera") + "\n\nALSO TODAY\n\u2022 Oxford: a study begins on data in AI research. ($COUR)"
        self.assertEqual(youtube_copy_problems(good(youtube_description=good_ticker)), {})
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=stray)))

    def test_the_index_recap_is_refused(self):
        self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=HOOK + " The Net Gain Edtech Index fell 2%.")))

    def test_links_hashtags_and_timestamps_are_refused(self):
        for bad in (HOOK + " See https://x.test", HOOK + " #EdTech", HOOK + "\n\n0:00 Intro\n1:10 Waterbury"):
            self.assertIn("youtube_description", youtube_copy_problems(good(youtube_description=bad)), bad)

    def test_too_many_duplicate_or_hash_tags(self):
        self.assertIn("youtube_tags", youtube_copy_problems(good(youtube_tags=[f"t{i}" for i in range(13)])))
        self.assertIn("youtube_tags", youtube_copy_problems(good(youtube_tags=["Google", "google", "a", "b", "c", "d"])))
        self.assertIn("youtube_tags", youtube_copy_problems(good(youtube_tags=["#Google", "a", "b", "c", "d", "e"])))


class TidyTests(unittest.TestCase):
    def test_a_header_with_a_colon_or_other_case_is_put_right(self):
        for header in ("ALSO TODAY:", "Also today:", "also today", "  ALSO TODAY  "):
            text = tidy_description(f"{HOOK}\n\n{header}\n\u2022 Google: a rally")
            self.assertEqual(text, f"{HOOK}\n\nALSO TODAY\n\u2022 Google: a rally", header)

    def test_dash_and_star_bullets_become_bullets(self):
        text = tidy_description(f"{HOOK}\n\nALSO TODAY\n- Google: a rally\n* Oak: shelved\n\u2022 Kansas: a vote")
        self.assertEqual(text.split("\n")[3:], ["\u2022 Google: a rally", "\u2022 Oak: shelved", "\u2022 Kansas: a vote"])

    def test_a_description_with_only_a_hook_is_unchanged(self):
        self.assertEqual(tidy_description(HOOK), HOOK)
        self.assertEqual(tidy_description(""), "")

    def test_tidied_text_passes_the_checks(self):
        self.assertEqual(youtube_copy_problems(good(youtube_description=tidy_description(f"{HOOK}\n\nAlso today:\n- Google: a rally"))), {})


class AssembleTests(unittest.TestCase):
    def test_split_and_first_sentence(self):
        hook, rest = split_description(HOOK + " More.\n\n" + ALSO)
        self.assertEqual(first_sentence(hook), HOOK)
        self.assertTrue(rest.startswith("ALSO TODAY"))
        self.assertEqual(split_description(""), ("", ""))
        self.assertEqual(split_description("Only a hook."), ("Only a hook.", ""))

    def test_the_full_order(self):
        text = assemble_description(HOOK + "\n\n" + ALSO, "https://x.test/y", "FOOTER", ["A", "B"], "CHAPTERS\n0:00 Intro")
        order = [text.index(part) for part in (HOOK, "Full show notes", "ALSO TODAY", "CHAPTERS", "FOOTER", "#A #B")]
        self.assertEqual(order, sorted(order))

    def test_hashtags_are_cleaned_and_deduplicated(self):
        self.assertEqual(hashtag_line(["K‑12", "#EdTech", "edtech", "Net Gain", "", None]), "#K12 #EdTech #NetGain")
        self.assertEqual(hashtag_line([]), "")


if __name__ == "__main__":
    unittest.main()
