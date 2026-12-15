import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import entities

SCRIPT = "In New Jersey, officials in the borough of Spotswood are weighing a seven-year municipal bond to cover a cyber theft that drained a transfer meant for the town's school district."


class Municipalities(unittest.TestCase):
    def test_the_place_name_is_what_follows_the_municipal_word(self):
        self.assertEqual(entities.municipality_place("Borough of Spotswood"), "Spotswood")
        self.assertEqual(entities.municipality_place("City of Vancouver"), "Vancouver")
        self.assertEqual(entities.municipality_place("The Town of Gilbert"), "Gilbert")
        self.assertIsNone(entities.municipality_place("Bristol City Council"))
        self.assertIsNone(entities.municipality_place("Department of Education"))

    def test_a_borough_tagged_as_an_organization_is_the_same_tag_as_the_place(self):
        raw = {"stories": [{"tags": [
            {"name": "Borough of Spotswood", "kind": "organization", "level": "", "parent": "", "quote": SCRIPT, "note": "Weighing a bond."},
            {"name": "Spotswood", "kind": "place", "level": "local", "parent": "new-jersey", "quote": SCRIPT, "note": "Lost funds."},
        ]}]}
        tags = entities.flatten_and_verify(raw, SCRIPT)
        self.assertEqual([(t["name"], t["kind"], t["parent"]) for t in tags], [("Spotswood", "place", "new-jersey")])

    def test_the_names_pass_does_not_add_a_municipality_as_an_organization(self):
        item = {"name": "Borough of Spotswood", "as_written": "borough of Spotswood", "kind": "organization", "note": ""}
        self.assertEqual(entities._new_name_tags([item], SCRIPT, set(), {}), [])


if __name__ == "__main__":
    unittest.main()
