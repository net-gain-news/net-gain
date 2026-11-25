"""Headline style rules. Operator, 2026-11-25: "Bromcom Breach Exposed 355K School Emails, Skipped ICO" became
"Bromcom Breach Exposes 355K School Emails" - titles are not past tense, and ICO is not a widely known term."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from metadata_generation import (
    AUDIT_SCHEMA,
    MAX_METADATA_ATTEMPTS,
    build_audit_system_prompt,
    build_system_prompt,
    find_style_problems,
    generate_metadata_for_episode,
)
from tests.test_headline_development import good_audit, meta, route

PAST = "Bromcom Breach Exposed 355K School Emails, Skipped ICO"
FIXED = "Bromcom Breach Exposes 355K School Emails"
CLEAN = {"verbs": [{"word": "Exposes", "form": "present"}], "unfamiliar_acronyms": []}


def style_audit(captivate=None, dev_fields=(True, True, True)):
    audit = good_audit(dev_fields)
    audit["title_style"] = {"captivate_title": captivate or CLEAN, "aioseo_title": CLEAN, "youtube_title": CLEAN}
    return audit


BROKEN = {"verbs": [{"word": "Exposed", "form": "past"}, {"word": "Skipped", "form": "past"}], "unfamiliar_acronyms": ["ICO"]}


class PromptTests(unittest.TestCase):
    def test_the_writer_is_told_present_tense_and_plain_words(self):
        prompt = build_system_prompt("Net Gain Edtech")
        self.assertIn("HEADLINE STYLE", prompt)
        self.assertIn("never the past tense", prompt)
        self.assertIn('"UK Regulator", not "ICO"', prompt)

    def test_the_audit_is_asked_for_both_and_told_what_is_not_past_tense(self):
        prompt = build_audit_system_prompt()
        self.assertIn("with its grammatical form AS WRITTEN", prompt)
        self.assertIn("unfamiliar_acronyms", prompt)
        self.assertIn("past_participle: a headline passive", prompt)
        self.assertIn("title_style", AUDIT_SCHEMA["required"])


class CheckTests(unittest.TestCase):
    def test_each_broken_rule_is_reported_for_its_title(self):
        problems = find_style_problems(style_audit(BROKEN))
        self.assertEqual(list(problems), ["captivate_title"])
        self.assertEqual(len(problems["captivate_title"]), 2)
        self.assertIn("Exposed, Skipped", problems["captivate_title"][0])
        self.assertIn("ICO", problems["captivate_title"][1])

    def test_the_code_not_the_model_decides_what_breaks_a_rule(self):
        # What the live model really returned on 2026-11-25 for correct present-tense titles.
        noisy = {"verbs": [{"word": "Exposes", "form": "past"}, {"word": "Skips", "form": "past"},
                           {"word": "Exposed", "form": "past_participle"}], "unfamiliar_acronyms": ["UK", "K\u201112", "U.S.", "AI", "NY"]}
        self.assertEqual(find_style_problems(style_audit(noisy)), {})
        was = {"verbs": [{"word": "Was", "form": "past"}], "unfamiliar_acronyms": ["SIS"]}
        self.assertEqual(len(find_style_problems(style_audit(was))["captivate_title"]), 2)

    def test_a_word_the_title_does_not_contain_is_ignored(self):
        audit = style_audit({"verbs": [{"word": "Skipped", "form": "past"}], "unfamiliar_acronyms": ["SIS"]})
        self.assertEqual(find_style_problems(audit, meta(FIXED)), {})
        self.assertEqual(len(find_style_problems(audit, meta("Bromcom SIS Skipped a Notice"))["captivate_title"]), 2)

    def test_clean_titles_and_a_missing_answer_pass(self):
        self.assertEqual(find_style_problems(style_audit()), {})
        self.assertEqual(find_style_problems(good_audit()), {})


class LoopTests(unittest.TestCase):
    def _run(self, metas, audits):
        fake, log = route(metas, audits)
        return log, generate_metadata_for_episode(fake, "Net Gain Edtech", "2026-11-25", "script")

    def test_a_past_tense_title_is_regenerated_with_the_problem_named(self):
        log, result = self._run([meta(PAST), meta(FIXED)], [style_audit(BROKEN), style_audit()])
        self.assertEqual(len(log["meta"]), 2)
        self.assertIn("BROKE A HEADLINE STYLE RULE", log["meta"][1])
        self.assertIn("captivate_title is in the past tense (Exposed, Skipped)", log["meta"][1])
        self.assertIn("(ICO); say what it is in plain words", log["meta"][1])
        self.assertEqual(result["captivate_title"], FIXED)

    def test_style_never_blocks_and_the_cleanest_attempt_wins_even_when_longer(self):
        longer_clean = "Bromcom Breach Exposes 355K School Email Addresses"
        log, result = self._run([meta(longer_clean), meta(PAST)],
                                [style_audit(dev_fields=(False, True, True)),
                                 style_audit(BROKEN, dev_fields=(False, True, True))])
        self.assertEqual(len(log["meta"]), MAX_METADATA_ATTEMPTS)
        self.assertEqual(result["captivate_title"], longer_clean)

    def test_stating_the_news_still_outranks_style(self):
        news_but_past, label = meta(PAST), meta("Bromcom Data Breach")
        _, result = self._run([label, news_but_past],
                              [style_audit(dev_fields=(False, True, True)), style_audit(BROKEN)])
        self.assertEqual(result["captivate_title"], PAST)


if __name__ == "__main__":
    unittest.main()
