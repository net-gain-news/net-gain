import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import entities
import gazetteer

# Sentences taken from real scripts (2026-10-15, 2026-11-18, 2026-11-19), the three cases the first audit found wrong.
NOV19 = (
    "Good afternoon. Boxlight's stock dilution and sell-off were cited as a factor in broader edtech market declines.\n\n"
    "Hackers have shut down phone lines at the Burnaby School District in British Columbia, Canada. The district of 29-thousand students has had network problems all week.\n\n"
    "And it's the final day of the OASBO ICT Winter Workshop in Richmond Hill, Ontario for Canadian K‑12 IT managers, CIOs, and school technology leaders.\n\n"
    "That's Net Gain Edtech for Thursday, November nineteenth.\n\n"
    "Show notes - story names and links:\n\n"
    "1. Caption that names a person — https://www.example.org/b\n"
)

OASBO_Q = "And it's the final day of the OASBO ICT Winter Workshop in Richmond Hill, Ontario for Canadian K-12 IT managers, CIOs, and school technology leaders."
BURNABY_Q = "Hackers have shut down phone lines at the Burnaby School District in British Columbia, Canada."


def tag(name, kind, quote, note="n", level="", parent=""):
    return {"name": name, "kind": kind, "level": level, "parent": parent, "quote": quote, "note": note}


def story(*tags):
    return {"summary": "s", "tags": list(tags)}


def fake_model(stories, decisions=None, fail_verify=False):
    def generate(**kw):
        if kw["response_schema"] is entities.VERIFY_SCHEMA:
            if fail_verify:
                raise RuntimeError("down")
            wanted = decisions or {}
            ids = [int(line.split(" | ")[0]) for line in kw["user_content"].splitlines()]
            names = {int(line.split(" | ")[0]): line.split(" | ")[1].split(" (")[0] for line in kw["user_content"].splitlines()}
            return json.dumps({"decisions": [{"id": i, "keep": wanted.get(names[i], False), "note": "Scheduled."} for i in ids]})
        return json.dumps({"stories": stories})
    return generate


class SlugAndScriptTests(unittest.TestCase):
    def test_slug_folds_case_accents_and_nonbreaking_hyphen(self):
        self.assertEqual(entities.slugify("K‑12 AI policy"), "k-12-ai-policy")
        self.assertEqual(entities.slugify("Montréal Schools & Boards"), "montreal-schools-and-boards")

    def test_link_lines_and_heading_are_removed(self):
        body = entities.spoken_script(NOV19)
        self.assertIn("OASBO", body)
        self.assertNotIn("Caption that names a person", body)
        self.assertNotIn("Show notes", body)

    def test_topic_names_match_their_slugs(self):
        self.assertEqual(entities.TOPIC_BY_SLUG["k-12-ai-policy"], "K‑12 AI policy")
        self.assertIn("edtech-mergers-and-acquisitions", entities.TOPIC_BY_SLUG)


class QuoteTests(unittest.TestCase):
    def test_exact_quote_even_with_curly_quotes_and_the_nonbreaking_hyphen(self):
        script_n = entities.norm(NOV19)
        self.assertTrue(entities.quote_in_script(OASBO_Q, script_n))
        self.assertTrue(entities.quote_in_script("Hackers have shut down phone lines ... in British Columbia, Canada.", script_n))

    def test_invented_or_short_quote_fails(self):
        script_n = entities.norm(NOV19)
        self.assertFalse(entities.quote_in_script("Acme will acquire Widgets Inc. for two billion dollars.", script_n))
        self.assertFalse(entities.quote_in_script("", script_n))
        self.assertFalse(entities.quote_in_script("Hackers", script_n))

    def test_an_inferred_province_does_not_need_to_be_in_the_quote(self):
        dropped = []
        tags = entities.flatten_and_verify({"stories": [story(tag("British Columbia", "place", "The district of 29-thousand students has had network problems all week.", level="region"),
                                                              tag("Atlantis", "place", "The district of 29-thousand students has had network problems all week.", level="region"))]},
                                           entities.spoken_script(NOV19), {}, dropped)
        self.assertEqual([t["name"] for t in tags], ["British Columbia"])          # a gazetteer place is inferred; an unknown one is checked
        self.assertEqual(dropped[0][0], "Atlantis")

    def test_known_short_forms_and_punctuated_names_are_recognised(self):
        self.assertTrue(entities.name_supported("U.S. Department of Education", "The Education Department said on Tuesday that it will pause the program."))
        self.assertTrue(entities.name_supported("Character.AI", "Character AI filed for bankruptcy protection last week."))

    def test_name_must_be_in_its_quote(self):
        self.assertTrue(entities.name_supported("Burnaby School District", BURNABY_Q))
        self.assertTrue(entities.name_supported("Federal Communications Commission", "The FCC proceeding closes today."))
        self.assertFalse(entities.name_supported("PowerSchool", BURNABY_Q))


class FlattenTests(unittest.TestCase):
    def run_flatten(self, stories, known=None):
        dropped = []
        tags = entities.flatten_and_verify({"stories": stories}, entities.spoken_script(NOV19), known, dropped)
        return tags, dropped

    def test_topic_without_a_supporting_sentence_is_dropped(self):
        tags, dropped = self.run_flatten([story(tag("Edtech mergers and acquisitions", "topic", "Boxlight agreed to be acquired by a private equity firm for ten dollars a share."))])
        self.assertEqual(tags, [])
        self.assertIn("its quote is not in the script", dropped[0][1])

    def test_topic_off_the_list_is_dropped(self):
        tags, dropped = self.run_flatten([story(tag("School bus safety", "topic", BURNABY_Q))])
        self.assertEqual(tags, [])
        self.assertIn("fixed list", dropped[0][1])

    def test_calendar_organization_is_kept(self):
        tags, _ = self.run_flatten([story(tag("OASBO", "organization", OASBO_Q, note="Its ICT Winter Workshop ends today in Richmond Hill, Ontario."))])
        self.assertEqual([t["name"] for t in tags], ["OASBO"])
        self.assertEqual(tags[0]["slug"], "oasbo")
        self.assertEqual(tags[0]["evidence"], OASBO_Q)

    def test_home_country_sponsor_and_the_show_itself_are_never_tags(self):
        tags, _ = self.run_flatten([story(tag("United States", "place", BURNABY_Q, level="country"), tag("Edsby", "company", BURNABY_Q),
                                          tag("Net Gain Edtech Index", "company", "That's Net Gain Edtech for Thursday, November nineteenth."))])
        self.assertEqual(tags, [])

    def test_two_spellings_of_one_organization_become_one_tag(self):
        tags, _ = self.run_flatten([story(tag("Ontario Association of School Business Officials", "organization", OASBO_Q)), story(tag("OASBO", "organization", OASBO_Q))])
        self.assertEqual([(t["name"], t["slug"]) for t in tags], [("OASBO", "oasbo")])

    def test_asbo_international_is_not_ontarios_oasbo(self):
        self.assertEqual(entities.gazetteer.CANONICAL_NAMES["association-of-school-business-officials-international"], "ASBO International")

    def test_known_spelling_is_restored_and_duplicates_merge(self):
        tags, _ = self.run_flatten([story(tag("burnaby school district", "place", BURNABY_Q, level="local", note="One.")),
                                    story(tag("Burnaby School District", "place", BURNABY_Q, level="local", note="Two."))],
                                   known={"Burnaby School District": "place"})
        self.assertEqual(len(tags), 1)
        self.assertEqual(tags[0]["name"], "Burnaby School District")
        self.assertEqual(tags[0]["note"], "One. Two.")


RECAP_SCRIPT = (
    "Here's the latest from Net Gain Edtech. Making news today: a district is hacked.\n\n"
    "Hackers broke into the Acme district and copied student records, the district said today.\n\n"
    "Tribal Group, a member of the Net Gain Edtech Index, jumped nineteen percent today after a higher takeover offer.\n\n"
    "A state board adopted a rule today limiting how vendors may use student data.\n\n"
    "The markets were good for edtech today. The Net Gain Edtech Index, our list of leading companies, closed up. "
    "3P Learning is weighing a possible sale of the company.\n\n"
    "What to watch for tomorrow: E-Rate reply comments are due to the commission.\n\n"
    "That's Net Gain Edtech for Monday, November thirtieth.\n"
)
RULE_Q = "A state board adopted a rule today limiting how vendors may use student data."
BREACH_Q = "Hackers broke into the Acme district and copied student records, the district said today."
SALE_Q = "3P Learning is weighing a possible sale of the company."
ERATE_Q = "What to watch for tomorrow: E-Rate reply comments are due to the commission."


def privacy_model(stories, keep_if, calls=None, fail=False):
    def generate(**kw):
        if kw["response_schema"] is entities.PRIVACY_SCHEMA:
            if fail:
                raise RuntimeError("down")
            if calls is not None:
                calls.append(kw["user_content"])
            blocks = kw["user_content"].split("\n\n")
            return json.dumps({"decisions": [
                {"id": n, "keep": keep_if in block, "quote": block.split("\n", 1)[1] if keep_if in block else "", "note": "A rule."}
                for n, block in enumerate(blocks)]})
        if kw["response_schema"] is entities.VERIFY_SCHEMA:
            return json.dumps({"decisions": []})
        return json.dumps({"stories": stories})
    return generate


class NewsOnlyTopicTests(unittest.TestCase):
    def test_news_stops_before_the_recap_even_when_a_story_names_the_index(self):
        news = entities.news_paragraphs(RECAP_SCRIPT, "Net Gain Edtech")
        self.assertEqual(len(news), 4)
        self.assertIn("jumped nineteen percent", news[2])
        self.assertNotIn("3P Learning", " ".join(news))

    def test_without_an_index_recap_the_calendar_and_signoff_still_end_the_news(self):
        script = "Intro here.\n\nStory one is here.\n\nWhat to watch for Monday: a vote.\n\nThat's Net Gain Edtech for Friday."
        self.assertEqual(entities.news_paragraphs(script, "Net Gain Edtech"), ["Intro here.", "Story one is here."])

    def test_topics_from_the_recap_or_calendar_are_dropped_but_names_there_are_kept(self):
        stories = [story(tag("Edtech mergers and acquisitions", "topic", SALE_Q), tag("E-Rate program", "topic", ERATE_Q),
                         tag("3P Learning", "company", SALE_Q),
                         tag("Edtech stocks and earnings", "topic",
                             "Tribal Group, a member of the Net Gain Edtech Index, jumped nineteen percent today after a higher takeover offer."))]
        report = {}
        out = entities.extract_entities(privacy_model(stories, "never"), "Net Gain Edtech", "d", RECAP_SCRIPT, {}, report=report)
        self.assertEqual({t["name"] for t in out if t["kind"] in ("topic", "company")}, {"Edtech stocks and earnings", "3P Learning"})
        self.assertEqual([why for _n, why in report["dropped"]], ["its quote is not from a news story"] * 2)

    def test_the_renamed_topic(self):
        self.assertEqual(entities.TOPIC_BY_SLUG["cyberattacks"], "Cyberattacks")
        self.assertNotIn("ransomware-attacks-on-schools", entities.TOPIC_BY_SLUG)


class PrivacyCheckTests(unittest.TestCase):
    STORIES = [story(tag("Student data privacy", "topic", BREACH_Q, note="breach")),
               story(tag("Student data privacy", "topic", RULE_Q, note="old note"))]

    def run_check(self, model):
        out = entities.extract_entities(model, "Net Gain Edtech", "d", RECAP_SCRIPT, {})
        return [t for t in out if t["slug"] == entities.PRIVACY_SLUG]

    def test_a_breach_report_loses_the_tag_and_a_privacy_story_keeps_it_with_its_own_note(self):
        calls = []
        tags = self.run_check(privacy_model(self.STORIES, "adopted a rule", calls))
        self.assertEqual([(t["evidence"], t["note"]) for t in tags], [(RULE_Q, "A rule.")])
        self.assertEqual(len(calls), 1)

    def test_a_breach_alone_gets_no_privacy_tag(self):
        stories = [story(tag("Student data privacy", "topic", BREACH_Q), tag("Cyberattacks", "topic", BREACH_Q))]
        out = entities.extract_entities(privacy_model(stories, "adopted a rule"), "Net Gain Edtech", "d", RECAP_SCRIPT, {})
        self.assertEqual([t["name"] for t in out if t["kind"] == "topic"], ["Cyberattacks"])

    def test_if_the_check_cannot_run_the_privacy_tag_is_left_off(self):
        self.assertEqual(self.run_check(privacy_model(self.STORIES + [story(tag("Cyberattacks", "topic", BREACH_Q))], "x", fail=True)), [])


class KindTests(unittest.TestCase):
    def test_school_districts_are_places_even_when_labelled_organizations(self):
        for name in ("Burnaby School District", "Richmond Public Schools", "Frederick County Public Schools", "Oneonta City School District"):
            self.assertEqual(entities.normalized_kind(name, "organization"), "place", name)

    def test_agencies_with_schools_in_the_name_stay_organizations(self):
        for name in ("Texas State Board of Education", "Schools, Health and Libraries Broadband Coalition", "Council of the Great City Schools",
                     "Columbia University's Teachers College", "EdTech Week", "Kansas Department of Education"):
            self.assertEqual(entities.normalized_kind(name, "organization"), "organization", name)

    def test_flatten_applies_it(self):
        dropped = []
        tags = entities.flatten_and_verify({"stories": [story(tag("Burnaby School District", "organization", BURNABY_Q, parent="British Columbia"))]},
                                           entities.spoken_script(NOV19), {}, dropped)
        self.assertEqual((tags[0]["kind"], tags[0]["level"], tags[0]["parent"]), ("place", "local", "british-columbia"))      # the model's parent is kept once it is a place


class ChainTests(unittest.TestCase):
    def test_district_gets_its_province_and_country(self):
        tags = entities.flatten_and_verify({"stories": [story(tag("Burnaby School District", "place", BURNABY_Q, level="local", parent="British Columbia"))]}, entities.spoken_script(NOV19))
        tags = entities.apply_place_chain(tags)
        by = {t["slug"]: t for t in tags}
        self.assertEqual(by["burnaby-school-district"]["parent"], "british-columbia")
        self.assertEqual(by["british-columbia"]["parent"], "canada")
        self.assertEqual(by["british-columbia"]["level"], "region")
        self.assertEqual(by["canada"]["level"], "country")
        self.assertEqual(by["canada"]["parent"], "")

    def test_us_state_has_no_country_parent(self):
        tags = entities.apply_place_chain([entities._tag("Houston Independent School District", "place", "", "texas", "local", "q")])
        by = {t["slug"]: t for t in tags}
        self.assertIn("texas", by)
        self.assertEqual(by["texas"]["parent"], "")
        self.assertNotIn("united-states", by)

    def test_gazetteer_province_is_put_under_canada_even_if_the_model_forgot(self):
        tags = entities.apply_place_chain([entities._tag("Ontario", "place", "", "", "", "q")])
        self.assertEqual({t["slug"]: t["parent"] for t in tags}, {"ontario": "canada", "canada": ""})


class ScanTests(unittest.TestCase):
    def test_candidate_found_when_the_model_missed_it(self):
        script = entities.spoken_script(NOV19)
        cands = entities.gazetteer_candidates(script, [], {})
        names = {c["name"] for c in cands}
        self.assertIn("British Columbia", names)
        self.assertIn("Canada", names)
        self.assertIn("Ontario", names)
        self.assertIn("OASBO", names)

    def test_already_tagged_names_are_not_candidates(self):
        script = entities.spoken_script(NOV19)
        have = [entities._tag("British Columbia", "place")]
        self.assertNotIn("British Columbia", {c["name"] for c in entities.gazetteer_candidates(script, have, {})})

    def test_ambiguous_names_need_the_verifier(self):
        script = "The New York Times reported that Washington lawmakers met in Georgia."
        names = {c["name"] for c in entities.gazetteer_candidates(script, [], {})}
        self.assertTrue({"New York", "Washington", "Georgia"} <= names)


class ExtractTests(unittest.TestCase):
    def test_the_three_reported_misses_are_fixed(self):
        model = [story(
            tag("Edtech mergers and acquisitions", "topic", "Boxlight agreed to be acquired by a private equity firm."),   # invented: dropped
            tag("Burnaby School District", "place", BURNABY_Q, level="local", parent="British Columbia"),
        )]
        out = entities.extract_entities(fake_model(model, {"OASBO": True, "Ontario": True, "British Columbia": True, "Canada": True}),
                                        "Net Gain Edtech", "2026-11-19", NOV19, {})
        names = {t["name"] for t in out}
        self.assertNotIn("Edtech mergers and acquisitions", names)
        self.assertTrue({"Burnaby School District", "British Columbia", "Canada", "OASBO"} <= names)
        self.assertNotIn("United States", names)
        self.assertEqual({t["slug"]: t["parent"] for t in out}["british-columbia"], "canada")

    def test_verifier_can_reject_a_candidate(self):
        out = entities.extract_entities(fake_model([story(tag("Burnaby School District", "place", BURNABY_Q, level="local", parent="British Columbia"))], {}),
                                        "S", "d", NOV19, {})
        self.assertNotIn("OASBO", {t["name"] for t in out})

    def test_scan_failure_keeps_the_models_tags(self):
        out = entities.extract_entities(fake_model([story(tag("Burnaby School District", "place", BURNABY_Q, level="local"))], fail_verify=True), "S", "d", NOV19, {})
        self.assertIn("Burnaby School District", {t["name"] for t in out})

    def test_report_lists_drops_and_scan_additions(self):
        report = {}
        entities.extract_entities(fake_model([story(tag("PowerSchool", "company", "PowerSchool settled the lawsuit with the state attorney general.")),
                                              story(tag("Burnaby School District", "place", BURNABY_Q, level="local"))], {"OASBO": True}),
                                  "S", "d", NOV19, {}, report=report)
        self.assertEqual(report["dropped"][0][0], "PowerSchool")
        self.assertIn("OASBO", report["scanned"])

    def test_cap_keeps_topics_and_companies_first(self):
        many = [tag(f"Place {i}", "place", BURNABY_Q, level="local") for i in range(45)]
        many = [dict(t, name=f"Burnaby Place {i}") for i, t in enumerate(many)]
        many.append(tag("K-12 AI policy", "topic", OASBO_Q))
        out = entities.extract_entities(fake_model([story(*many)]), "S", "d", NOV19, {})
        self.assertEqual(len(out), entities.MAX_ENTITIES)
        self.assertEqual(out[0]["kind"], "topic")

    def test_empty_result_is_an_error(self):
        with self.assertRaises(ValueError):
            entities.extract_entities(fake_model([]), "S", "d", "Just a short script with nothing named in it at all.", {})


# Real sentences from the 2026-12-04 and 2026-12-08 newscasts, whose companies were never tagged.
DEC = (
    "Here's the latest from Net Gain Edtech, brought to you by Edsby.\n\n"
    "The district has had reports that personal data has been accessed from Oxnard Union's Edupoint Synergy SIS.\n\n"
    "The index's standout mover was 3P Learning, owner of Mathletics and Reading Eggs, which added fourteen percent.\n\n"
    "Shares of Boxlight fell after Nasdaq's notice, and a group calling itself Qilin claimed the attack.\n"
)


def named(written, kind, name=None):
    return {"as_written": written, "name": name or written, "kind": kind, "note": "n"}


def names_model(names, stories=()):
    def generate(**kw):
        if kw["response_schema"] is entities.NAMES_SCHEMA:
            return json.dumps({"names": names})
        if kw["response_schema"] is entities.VERIFY_SCHEMA:
            return json.dumps({"decisions": []})
        return json.dumps({"stories": list(stories)})
    return generate


class CompanyPassTests(unittest.TestCase):
    def test_companies_the_tagging_call_skipped_are_added_and_products_are_not(self):
        out = entities.extract_entities(names_model([
            named("Edupoint", "company"), named("Synergy", "product"), named("3P Learning", "company"),
            named("Mathletics", "product"), named("Reading Eggs", "product"),
        ]), "Net Gain Edtech", "d", DEC, {})
        self.assertEqual([(t["name"], t["kind"]) for t in out], [("Edupoint", "company"), ("3P Learning", "company")])
        self.assertTrue(all(t["evidence"] in DEC and t["slug"] for t in out))

    def test_invented_names_non_companies_exchanges_and_the_sponsor_are_not_tags(self):
        dropped = []
        out = entities.find_names(names_model([
            named("PowerSchool", "company"), named("Qilin", "criminal_group"), named("Jane Doe", "person"),
            named("Nasdaq", "company"), named("Edsby", "company"), named("Net Gain Edtech", "company"),
            named("Oxnard Union", "company", "Oxnard Union High School District"), named("Boxlight", "company"),
        ]), "Net Gain Edtech", DEC, [], {}, dropped)
        self.assertEqual([t["name"] for t in out], ["Boxlight"])
        self.assertEqual(dropped[0][0], "PowerSchool")

    def test_a_company_already_tagged_in_another_spelling_is_not_added_twice(self):
        have = [entities._tag("Boxlight Corporation", "company")]
        self.assertEqual(entities.find_names(names_model([named("Boxlight", "company")]), "S", DEC, have, {}), [])

    def test_the_spelling_in_use_wins(self):
        out = entities.find_names(names_model([named("Boxlight", "company")]), "S", DEC, [], {"Boxlight Corporation": "company"})
        self.assertEqual([t["name"] for t in out], ["Boxlight Corporation"])

    def test_organizations_are_added_too_even_with_only_common_words_in_the_name(self):
        script = "The plans were laid before Parliament by the Department for Education.\n"
        out = entities.find_names(names_model([
            named("Parliament", "organization", "UK Parliament"), named("Department for Education", "organization"),
        ]), "S", script, [], {})
        self.assertEqual([(t["name"], t["kind"]) for t in out],
                         [("UK Parliament", "organization"), ("Department for Education", "organization")])

    def test_the_kind_already_in_use_wins(self):
        out = entities.find_names(names_model([named("Boxlight", "organization")]), "S", DEC, [], {"Boxlight Corporation": "company"})
        self.assertEqual([(t["name"], t["kind"]) for t in out], [("Boxlight Corporation", "company")])

    def test_a_second_reading_adds_what_the_first_missed(self):
        asked = []

        def generate(**kw):
            asked.append(kw["user_content"])
            second = "ALREADY LISTED" in kw["user_content"]
            return json.dumps({"names": [named("3P Learning", "company") if second else named("Edupoint", "company")]})

        out = entities.find_names(generate, "S", DEC, [], {})
        self.assertEqual([t["name"] for t in out], ["Edupoint", "3P Learning"])
        self.assertIn("- Edupoint", asked[1].split("ALREADY LISTED")[1])

    def test_a_name_after_an_abbreviation_is_found_whole(self):
        script = "The summit is run by the U.S. Association of Latino Administrators.\n"
        out = entities.find_names(names_model([named("U.S. Association of Latino Administrators", "organization")]), "S", script, [], {})
        self.assertEqual(len(out), 1)

    def test_well_known_products_are_not_companies(self):
        script = "The ban covers YouTube and Instagram.\n"
        self.assertEqual(entities.find_names(names_model([named("YouTube", "company"), named("Instagram", "company")]), "S", script, [], {}), [])

    def test_a_note_that_names_a_person_is_left_empty(self):
        script = "Jane Doe is to lead the Oklahoma Department of Education.\n"
        item = dict(named("Oklahoma Department of Education", "organization"), note="Doe is to lead it.")
        out = entities.find_names(names_model([item, named("Jane Doe", "person")]), "S", script, [], {})
        self.assertEqual([(t["name"], t["note"]) for t in out], [("Oklahoma State Department of Education", "")])

    def test_a_long_organization_name_is_not_thrown_away(self):
        name = "North Carolina Principals and Assistant Principals' Association"
        out = entities.find_names(names_model([named(name, "organization")]), "S", f"And the {name} opens its symposium.\n", [], {})
        self.assertEqual([t["name"] for t in out], [name])

    def test_the_names_pass_failing_keeps_the_other_tags(self):
        def generate(**kw):
            if kw["response_schema"] is entities.NAMES_SCHEMA:
                raise RuntimeError("down")
            if kw["response_schema"] is entities.VERIFY_SCHEMA:
                return json.dumps({"decisions": []})
            return json.dumps({"stories": [story(tag("Edupoint", "company",
                    "The district has had reports that personal data has been accessed from Oxnard Union's Edupoint Synergy SIS."))]})
        out = entities.extract_entities(generate, "S", "d", DEC, {})
        self.assertEqual([t["name"] for t in out], ["Edupoint"])


class BackfillNamesTests(unittest.TestCase):
    def test_only_new_names_are_added_and_stored_tags_stay_as_they_are(self):
        import backfill_entities

        kept = dict(entities._tag("Boxlight Corporation", "company", "hand-checked note"), evidence="by hand")
        episodes = [{"id": 7, "meta": {"ng_entities": [kept], "ng_script_final": DEC, "ng_episode_date": "d"}}]
        proposals = backfill_entities.names_preview(names_model([named("Boxlight", "company"), named("3P Learning", "company")]), "S", episodes)
        self.assertEqual([t["name"] for t in proposals["7"]], ["3P Learning"])

        saved = {}

        class WP:
            def update_episode_meta(self, episode_id, meta):
                saved[episode_id] = meta["ng_entities"]

        backfill_entities.names_apply(WP(), episodes, proposals)
        self.assertEqual(saved[7][0], kept)
        self.assertEqual([t["name"] for t in saved[7]], ["Boxlight Corporation", "3P Learning"])


class FakeWP:
    def __init__(self, meta, fail=False):
        self.meta, self.fail, self.updates = meta, fail, []

    def get_episode(self, _id):
        return {"id": _id, "meta": self.meta}

    def list_episodes_for_show(self, _show):
        return [{"id": 1, "meta": {"ng_entities": [{"name": "Burnaby School District", "kind": "place"}]}}]

    def update_episode_meta(self, _id, fields):
        if self.fail:
            raise RuntimeError("boom")
        self.updates.append(fields)


class EnsureTests(unittest.TestCase):
    GOOD = staticmethod(fake_model([story(tag("Burnaby School District", "place", BURNABY_Q, level="local"))], {}))

    def test_stores_tags_once(self):
        wp = FakeWP({"ng_script_final": NOV19, "ng_episode_date": "2026-11-19"})
        entities.ensure_entities(wp, self.GOOD, {"id": 9, "name": "S"}, 5)
        self.assertEqual(wp.updates[0]["ng_entities"][0]["kind"], "place")

    def test_existing_tags_are_kept_unless_forced(self):
        wp = FakeWP({"ng_script_final": NOV19, "ng_entities": [{"name": "X"}]})
        self.assertEqual(entities.ensure_entities(wp, self.GOOD, {"id": 9, "name": "S"}, 5), [{"name": "X"}])
        self.assertEqual(wp.updates, [])

    def test_failure_never_raises(self):
        self.assertIsNone(entities.ensure_entities(FakeWP({"ng_script_final": NOV19}, fail=True), self.GOOD, {"id": 9, "name": "S"}, 5))
        self.assertIsNone(entities.ensure_entities(FakeWP({"ng_script_final": NOV19}), lambda **kw: "not json", {"id": 9, "name": "S"}, 5))


if __name__ == "__main__":
    unittest.main()
