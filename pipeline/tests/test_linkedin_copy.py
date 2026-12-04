"""The LinkedIn post's words, its tagged link and its picture (2026-11-28)."""
import io
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageChops, ImageDraw

import linkedin_art
import linkedin_copy as lc
import linkedin_post as lp
import tick

PAGE = "https://netgain.news/edtech/bromcom/"
TAGGED = PAGE + "?utm_source=linkedin&utm_medium=social&utm_campaign=daily_newscast"
HEADLINE = "Bromcom Breach Exposes 355K School Emails"
OPENING = "A breach at UK vendor Bromcom has exposed 355,000 staff and pupil emails through a legacy login system."
NAMES = ["UK SIS Vendor Bromcom Breach Exposes 355,000 School Emails",
         "New York Assembly Launches Inquiry Into AI's Classroom Impact",
         "Hochul Signs Five-Year Ban on AI Chatbot Toys"]
LINKS = [{"title": name, "url": f"https://example.com/{i}"} for i, name in enumerate(NAMES)]


def good_audit(**over):
    audit = {
        "opening_story": 1, "unsupported_claims": [], "opening_main_verbs": [{"word": "has", "form": "present"}, {"word": "exposed", "form": "past_participle"}],
        "unfamiliar_acronyms": [], "opening_adds_to_headline": True, "opening_stands_alone": True, "opening_reads_naturally": True,
    }
    audit.update(over)
    return audit


def model(openings, audits):
    log = {"write": [], "audit": []}

    def fake(system, user_content, tools, response_schema):
        assert tools == []
        if response_schema is lc.AUDIT_SCHEMA:
            log["audit"].append(user_content)
            return json.dumps(audits[min(len(log["audit"]), len(audits)) - 1])
        log["write"].append(user_content)
        return json.dumps({"opening": openings[min(len(log["write"]), len(openings)) - 1]})

    return fake, log


class HeadlineCaseTests(unittest.TestCase):
    def check(self, before, after):
        self.assertEqual(lc.headline_case(before), after)
        self.assertEqual(before.lower(), after.lower())          # only capitalization ever changes

    def test_the_lines_that_were_published_mismatched_now_match(self):
        self.check("Siegel Family Endowment earmarks 28 million dollars for edtech",
                   "Siegel Family Endowment Earmarks 28 Million Dollars for Edtech")
        self.check("Boxlight Shares Plunge as Nasdaq Trading-Suspension Deadline Arrives",
                   "Boxlight Shares Plunge as Nasdaq Trading-Suspension Deadline Arrives")
        self.check(lc.MARKET_TODAY, "Today's Movement of Top Public Edtech Company Share Prices")
        self.check(lc.MARKET_LATER, "How Top Public Edtech Company Share Prices Moved")

    def test_names_and_styled_words_are_left_alone(self):
        self.check("iPad and edX deals at xAI, ICO says in UK", "iPad and edX Deals at xAI, ICO Says in UK")
        self.check("K\u201112 buyers weigh i-Ready and netgain.news for $28M", "K\u201112 Buyers Weigh i-Ready and netgain.news for $28M")

    def test_a_capital_the_editor_gave_a_possible_verb_part_stays(self):
        self.check("Maryland School Board Candidates Weigh In on AI", "Maryland School Board Candidates Weigh In on AI")
        self.check("Candidates weigh in on AI", "Candidates Weigh in on AI")

    def test_small_words_and_compounds(self):
        self.check("The back-to-school opt-in plan As written", "The Back-to-School Opt-In Plan as Written")
        self.check("Texas: a vote on AI-powered tutors to wait for", "Texas: A Vote on AI-Powered Tutors to Wait For")
        self.check("Boxlight closes Series A round", "Boxlight Closes Series A Round")
        self.check('states sue over "the chatbot" - an update', 'States Sue Over "the Chatbot" - An Update')

    def test_empty_text(self):
        self.assertEqual(lc.headline_case(""), "")
        self.assertEqual(lc.headline_case(None), "")


class FormatTests(unittest.TestCase):
    def test_the_post_is_the_operators_format_line_for_line(self):
        self.assertEqual(lc.assemble(OPENING, NAMES, TAGGED, 267, same_day=True), "\n".join([
            "Today: " + OPENING,
            "",
            f"\u25b6 Listen (4\u00bd minutes) or transcript: {TAGGED}",
            "",
            "Also in our edtech newscast today:",
            *[f"\u2022 {lc.headline_case(name)}" for name in NAMES[1:]],
            "\u2022 Today's Movement of Top Public Edtech Company Share Prices",
            "",
            "And what each development means for people working in education.",
            "",
            "A new episode every weekday after markets close.",
        ]))

    def test_the_lead_story_is_told_once_by_the_top_line_and_never_listed(self):
        text = lc.assemble(OPENING, NAMES, TAGGED, 267, same_day=True)
        self.assertNotIn(NAMES[0], text)

    def test_with_no_written_sentence_the_first_story_name_opens_and_is_not_listed_twice(self):
        text = lc.assemble(None, NAMES, TAGGED, 267, same_day=True)
        self.assertTrue(text.startswith("Today: " + NAMES[0] + "\n"))
        self.assertEqual(text.count(NAMES[0]), 1)
        self.assertIn("\u2022 " + lc.headline_case(NAMES[1]), text)

    def test_a_post_made_after_the_episodes_day_never_says_today(self):
        text = lc.assemble(OPENING, NAMES, TAGGED, 267, same_day=False)
        self.assertNotIn("today", text.lower())
        self.assertIn("Also in this edtech newscast:", text)

    def test_story_names_are_the_editors_own_words_each_once(self):
        links = LINKS + [{"title": NAMES[0], "url": "https://second.source/"}, {"title": "  ", "url": "x"}, "junk"]
        self.assertEqual(lc.story_names(links), NAMES)
        self.assertEqual(lc.story_names(None), [])
        with self.assertRaises(lc.LinkedInCopyError):
            lc.assemble(OPENING, [], TAGGED, 267, same_day=True)

    def test_the_length_is_said_to_the_nearest_half_minute(self):
        self.assertEqual([lc.minutes_label(s) for s in (267, 241, 316, 60, 0, None)],
                         ["4\u00bd minutes", "4 minutes", "5\u00bd minutes", "1 minute", "", ""])
        self.assertIn("\u25b6 Listen or transcript: ", lc.assemble(OPENING, NAMES, TAGGED, None, same_day=True))


class JudgeTests(unittest.TestCase):
    def test_a_good_sentence_has_no_problems(self):
        self.assertEqual(lc.judge(OPENING, good_audit()), ([], []))

    def test_the_wrong_story_or_an_unsupported_claim_is_never_posted(self):
        self.assertTrue(lc.judge(OPENING, good_audit(opening_story=2))[0])
        hard, _ = lc.judge(OPENING, good_audit(unsupported_claims=["says 500,000 addresses"]))
        self.assertIn("500,000", " ".join(hard))

    def test_a_past_tense_main_verb_is_never_posted(self):
        past = "Bromcom exposed 355,000 email addresses at UK schools."
        self.assertTrue(lc.judge(past, good_audit(opening_main_verbs=[{"word": "exposed", "form": "past"}]))[0])
        # the checker sometimes calls a present "-s" verb past; a word not in the line is ignored too
        noise = good_audit(opening_main_verbs=[{"word": "reaches", "form": "past"}, {"word": "skipped", "form": "past"}])
        self.assertEqual(lc.judge("Bromcom's breach reaches 5,000 schools.", noise)[0], [])

    def test_weak_sentences_ask_for_another_try(self):
        hard, soft = lc.judge(OPENING, good_audit(opening_adds_to_headline=False, opening_stands_alone=False, opening_reads_naturally=False))
        self.assertEqual((hard, len(soft)), ([], 3))

    def test_a_leading_today_and_a_bullet_mark_are_removed(self):
        self.assertEqual(lc.clean_opening("\u2022 Today:  Something happens."), "Something happens.")


class LoopTests(unittest.TestCase):
    def test_the_writer_sees_the_headline_and_a_clean_sentence_costs_two_calls(self):
        fake, log = model([OPENING], [good_audit()])
        self.assertEqual(lc.write_opening(fake, "Net Gain Edtech", HEADLINE, "script"), OPENING)
        self.assertIn(HEADLINE, log["write"][0])
        self.assertEqual((len(log["write"]), len(log["audit"])), (1, 1))

    def test_a_problem_is_sent_back_for_another_try(self):
        fake, log = model([OPENING], [good_audit(opening_adds_to_headline=False), good_audit()])
        lc.write_opening(fake, "Net Gain Edtech", HEADLINE, "script")
        self.assertIn("only repeats the headline", log["write"][1])

    def test_a_sentence_with_only_soft_problems_is_used_in_the_end(self):
        fake, log = model([OPENING], [good_audit(opening_reads_naturally=False)])
        self.assertEqual(lc.write_opening(fake, "N", HEADLINE, "script"), OPENING)
        self.assertEqual(len(log["write"]), lc.MAX_ATTEMPTS)

    def test_sentences_that_are_never_safe_raise(self):
        fake, _ = model([OPENING], [good_audit(unsupported_claims=["x"])])
        with self.assertRaises(lc.LinkedInCopyError):
            lc.write_opening(fake, "N", HEADLINE, "script")

    def test_no_script_raises_without_calling_the_model(self):
        with self.assertRaises(lc.LinkedInCopyError):
            lc.write_opening(Mock(side_effect=AssertionError), "N", HEADLINE, "")


class LinkTests(unittest.TestCase):
    def test_the_link_is_tagged_and_keeps_any_other_query(self):
        self.assertEqual(lp.tag_link(PAGE), TAGGED)
        self.assertEqual(lp.tag_link(TAGGED), TAGGED)
        self.assertTrue(lp.tag_link(PAGE + "?v=2").startswith(PAGE + "?v=2&utm_source=linkedin"))
        self.assertEqual(lp.tag_link(""), "")

    def test_an_existing_post_is_found_whether_or_not_its_link_is_tagged(self):
        for source in (PAGE, TAGGED):
            self.assertTrue(lp.post_mentions_episode({"content": {"article": {"source": source}}}, PAGE))
        commentary = lp.format_commentary("Listen: " + TAGGED)
        self.assertTrue(lp.post_mentions_episode({"commentary": commentary}, PAGE))
        self.assertFalse(lp.post_mentions_episode({"content": {"article": {"source": "https://netgain.news/edtech/other/"}}}, PAGE))

    def test_reserved_characters_are_escaped_and_hashtags_close_the_post(self):
        text = lp.format_commentary("▶ Listen (4 minutes): x", ["education", "K-12"])
        self.assertEqual(text, "▶ Listen \\(4 minutes\\): x\n\n{hashtag|\\#|education} {hashtag|\\#|K12}")


def art(width=1200, height=630):
    image = Image.new("RGB", (width, height), (110, 144, 180))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 511, width, height), fill=(31, 42, 58))
    draw.rectangle((44, 556, 330, 590), fill=(243, 237, 227))        # stands in for the logo
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class PictureTests(unittest.TestCase):
    def build(self, seconds=267):
        return Image.open(io.BytesIO(linkedin_art.build_linkedin_image(art(), seconds))).convert("RGB")

    def near(self, pixel, colour):
        self.assertTrue(all(abs(a - b) <= 8 for a, b in zip(pixel, colour)), (pixel, colour))

    def test_it_is_a_jpeg_of_linkedins_size(self):
        data = linkedin_art.build_linkedin_image(art(), 267)
        image = Image.open(io.BytesIO(data))
        self.assertEqual((image.format, image.size), ("JPEG", (1200, 627)))

    def test_the_websites_white_play_button_with_a_denim_triangle_is_built_in(self):
        image = self.build()
        centre_y = round(630 * 0.411)
        self.near(image.getpixel((600, centre_y)), linkedin_art.DENIM)           # the triangle sits on the centre
        self.near(image.getpixel((600 - 70, centre_y)), (255, 255, 255))         # the disc is 180 px across
        self.near(image.getpixel((600, centre_y - 80)), (255, 255, 255))
        self.near(image.getpixel((600 - 100, centre_y)), (110, 144, 180))

    def test_the_logo_and_footer_are_not_moved(self):
        source = Image.open(io.BytesIO(art())).convert("RGB").crop((0, 511, 1200, 627))
        footer = self.build().crop((0, 511, 1200, 627))
        self.assertLessEqual(max(channel[1] for channel in ImageChops.difference(source, footer).getextrema()), 24)    # jpeg noise only

    def test_the_length_box_sits_at_the_bottom_right_only_when_the_length_is_known(self):
        box_edge = (round(1200 * (1 - 0.022)) - 4, round(630 * (1 - 0.225)) - 4)
        self.near(self.build(267).getpixel(box_edge), (255, 255, 255))
        self.near(self.build(None).getpixel(box_edge), (110, 144, 180))
        self.assertEqual([linkedin_art.length_label(s) for s in (267, 3723, 0, "x")], ["4:27", "1:02:03", "", ""])


class PostingTests(unittest.TestCase):
    META = {"ng_url_website": PAGE, "ng_meta_captivate_notes": "<p>Notes.</p>", "ng_meta_captivate_title": HEADLINE,
            "ng_script_final": "script", "ng_story_links": LINKS, "ng_audio_seconds": 267, "ng_episode_date": "2026-11-30", "ng_image_1200x630_id": 5,
            "ng_image_16x9_id": 6}
    SHOW = {"id": 16, "name": "Net Gain Edtech", "script_timezone": "America/New_York", "site_timezone": "UTC",
            "linkedin": {"enabled": True, "page_id": 146769492, "hashtags": ["education", "edtech", "K12"]}, "pending_actions": []}
    EPISODE = {"id": 800, "episode_date": "2026-11-30",
               "step_status": {"website_published": {"status": "done", "at": "2026-11-30 22:30:00"}}}

    def post(self, generate_fn, now=datetime(2026, 11, 30, 22, 35, tzinfo=timezone.utc), pending=()):
        wp = Mock()
        wp.get_episode.return_value = {"meta": dict(self.META), "title": {"rendered": "T"}}
        wp.get_attachment_url.side_effect = lambda attachment, original=False: f"https://x/{attachment}"
        wp.download_binary.return_value = art()
        client = Mock(expires_at=None)
        client.find_post.return_value = None
        client.upload_image.return_value = "urn:li:image:1"
        client.create_post.return_value = "urn:li:share:1"
        with patch.object(tick, "send_notice") as notice, patch.object(tick, "notify_failure"):
            tick.post_episode_to_linkedin(wp, client, {}, self.SHOW, self.EPISODE, list(pending), now=now, generate_fn=generate_fn)
        return client, notice

    def test_the_new_text_tagged_link_and_built_picture_are_posted(self):
        client, notice = self.post(model([OPENING], [good_audit()])[0])
        payload = client.create_post.call_args[0][0]
        self.assertTrue(payload["commentary"].startswith("Today: A breach at UK vendor Bromcom"))
        self.assertIn("\u25b6 Listen \\(4\u00bd minutes\\) or transcript: ", payload["commentary"])
        self.assertIn("\u2022 Hochul Signs Five-Year Ban on AI Chatbot Toys", payload["commentary"])
        self.assertTrue(payload["commentary"].endswith("{hashtag|\\#|K12}"))
        self.assertEqual(payload["content"]["article"]["source"], TAGGED)
        picture = client.upload_image.call_args[0][1]
        self.assertEqual(Image.open(io.BytesIO(picture)).size, (1200, 627))
        notice.assert_not_called()

    def test_a_sponsor_line_is_tagged_between_the_schedule_line_and_the_hashtags(self):
        show = dict(self.SHOW, linkedin=dict(self.SHOW["linkedin"], sponsor={
            "line": "Brought to you by @Edsby, the student success platform for K-12.", "name": "Edsby", "page_id": 2982655}))
        with patch.object(self.__class__, "SHOW", show):
            client, _ = self.post(model([OPENING], [good_audit()])[0])
        text = client.create_post.call_args[0][0]["commentary"]
        self.assertIn("A new episode every weekday after markets close.\n\nBrought to you by @[Edsby](urn:li:organization:2982655), "
                      "the student success platform for K\u201112.\n\n{hashtag|", text)
        self.assertTrue(text.endswith("{hashtag|\\#|K12}"))

    def test_the_next_day_it_does_not_say_today(self):
        asked = [{"id": "a", "action": "post_linkedin", "status": "pending"}]      # an old episode is only posted when asked
        client, _ = self.post(model([OPENING], [good_audit()])[0], now=datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc), pending=asked)
        self.assertTrue(client.create_post.call_args[0][0]["commentary"].startswith("A breach at UK"))

    def test_if_no_sentence_can_be_written_the_first_story_name_opens_and_the_operator_is_told(self):
        client, notice = self.post(Mock(side_effect=RuntimeError("model down")))
        self.assertTrue(client.create_post.call_args[0][0]["commentary"].startswith("Today: UK SIS Vendor Bromcom"))
        self.assertIn("first story's name", notice.call_args.args[2])

    def test_an_episode_with_no_story_names_gets_the_earlier_format(self):
        with patch.dict(self.META, {"ng_story_links": []}):
            client, notice = self.post(model([OPENING], [good_audit()])[0])
        self.assertTrue(client.create_post.call_args[0][0]["commentary"].startswith("Today in edtech:\n\nNotes."))
        self.assertIn("earlier format", notice.call_args.args[2])


class SponsorFooterTests(unittest.TestCase):
    SPONSOR = {"line": "Brought to you by @Edsby, the student success platform for K-12.", "name": "Edsby", "page_id": 2982655}
    TAG = "@[Edsby](urn:li:organization:2982655)"

    def test_the_name_with_an_at_sign_becomes_a_real_tag_and_k12_gets_its_non_breaking_hyphen(self):
        self.assertEqual(
            lp.sponsor_footer(self.SPONSOR),
            f"Brought to you by {self.TAG}, the student success platform for K‑12.",
        )

    def test_no_line_or_nothing_set_adds_nothing(self):
        self.assertEqual(lp.sponsor_footer(None), "")
        self.assertEqual(lp.sponsor_footer({}), "")
        self.assertEqual(lp.sponsor_footer(dict(self.SPONSOR, line="  ")), "")

    def test_without_a_page_number_or_name_it_is_plain_words_with_no_tag(self):
        for broken in (dict(self.SPONSOR, page_id=0), dict(self.SPONSOR, page_id=None), dict(self.SPONSOR, name="")):
            text = lp.sponsor_footer(broken)
            self.assertNotIn("urn:li:", text)
            self.assertIn("Brought to you by \\@Edsby", text)

    def test_a_line_that_does_not_carry_at_name_is_plain_words(self):
        text = lp.sponsor_footer(dict(self.SPONSOR, line="Brought to you by Edsby."))
        self.assertEqual(text, "Brought to you by Edsby.")

    def test_other_reserved_characters_in_the_line_stay_escaped(self):
        text = lp.sponsor_footer(dict(self.SPONSOR, line="Thanks (again) to @Edsby #sponsor"))
        self.assertIn("\\(again\\)", text)
        self.assertIn("\\#sponsor", text)
        self.assertIn(self.TAG, text)

    def test_it_sits_after_the_post_and_before_the_hashtags(self):
        text = lp.format_commentary("Listen: x", ["education", "edtech"], footer=lp.sponsor_footer(self.SPONSOR))
        order = [text.index("Listen"), text.index(self.TAG), text.index("{hashtag|")]
        self.assertEqual(order, sorted(order))
        self.assertIn(f"\n\nBrought to you by {self.TAG}", text)
        self.assertTrue(text.index("{hashtag|") > text.index("K‑12."))

    def test_no_footer_leaves_the_post_exactly_as_before(self):
        self.assertEqual(lp.format_commentary("Listen: x", ["a1"]), lp.format_commentary("Listen: x", ["a1"], footer=""))

    def test_the_earlier_show_notes_format_carries_it_too(self):
        text = lp.build_commentary(["Story."], "https://x.test/a/", ["edtech"], footer=lp.sponsor_footer(self.SPONSOR))
        self.assertLess(text.index("https://x.test"), text.index(self.TAG))
        self.assertLess(text.index(self.TAG), text.index("{hashtag|"))

    def test_the_post_limit_counts_the_footer(self):
        with self.assertRaises(lp.LinkedInPostError):
            lp.format_commentary("x" * 2980, [], footer=lp.sponsor_footer(self.SPONSOR))


if __name__ == "__main__":
    unittest.main()
