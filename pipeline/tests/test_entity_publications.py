import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import entities
import gazetteer

SCRIPT = ("Education Week hosts a live webinar on digital curriculum, and PowerSchool joins it. "
          "The EdWeek Market Brief Summit concludes in Nashville, and The 74 reported it.")


class Publications(unittest.TestCase):
    def test_publications_are_recognised_with_or_without_the(self):
        for name in ("Education Week", "EdWeek Market Brief", "The 74", "The New York Times", "BleepingComputer", "K‑12 Dive"):
            self.assertTrue(gazetteer.is_publication(entities.slugify(name)), name)

    def test_companies_and_bodies_are_not_publications(self):
        for name in ("PowerSchool", "Pearson", "McGraw Hill", "Tes", "Comparitech", "Thomson Reuters", "Bloomberg Philanthropies"):
            self.assertFalse(gazetteer.is_publication(entities.slugify(name)), name)

    def test_neither_tagging_path_keeps_a_publication(self):
        items = [{"name": n, "as_written": n, "kind": "company", "note": ""} for n in ("Education Week", "PowerSchool", "The 74")]
        found = entities._new_name_tags(items, SCRIPT, set(), {})
        self.assertEqual([t["name"] for t in found], ["PowerSchool"])
        raw = {"stories": [{"tags": [{"name": i["name"], "kind": "company", "level": "", "parent": "", "quote": SCRIPT, "note": ""} for i in items]}]}
        self.assertEqual([t["name"] for t in entities.flatten_and_verify(raw, SCRIPT)], ["PowerSchool"])

    def test_the_name_scan_does_not_bring_back_an_earlier_publication_tag(self):
        self.assertEqual(entities.gazetteer_candidates(SCRIPT, [], {"EdWeek Market Brief": "company"}), [
            c for c in entities.gazetteer_candidates(SCRIPT, [], {}) ])


if __name__ == "__main__":
    unittest.main()
