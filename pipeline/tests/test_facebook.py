"""Facebook posting: the post text, the client's guards, and the tick step (due check, one post, no duplicates)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import facebook_client
import facebook_post as fp
import tick
from facebook_client import FacebookClient, FacebookError

PAGE = "https://netgain.news/edtech/australia-curbs-school-ai/"
NOW = datetime(2026, 11, 20, 21, 50, 0, tzinfo=timezone.utc)
FB = {"enabled": True, "since": "2026-11-20 00:00:00", "page_id": "1569875392870425"}
RECORD = {"pages": {"1569875392870425": {"access_token": "PAGE-TOKEN"}}}
WORDING = ("Today: Australia moves to curb AI in classrooms.\n\n▶ Listen (4 minutes) or transcript: "
           + PAGE + "?utm_source=linkedin&utm_medium=social&utm_campaign=daily_newscast\n\n"
           "Brought to you by @Edsby, the student success platform for K\u201112.\n\n#education #edtech #K12")
SHOW_LINKEDIN = {"sponsor": {"name": "Edsby", "line": "Brought to you by @Edsby.", "page_id": 2982655}}


def _show(**over):
    show = {"id": 16, "name": "Net Gain Edtech", "site_timezone": "UTC", "script_timezone": "UTC",
            "facebook": dict(FB), "linkedin": SHOW_LINKEDIN, "pending_actions": []}
    show.update(over)
    return show


def _episode(facebook="pending", website="done", state="finalized"):
    return {"id": 700, "episode_date": "2026-11-20", "finalization": {"state": state},
            "step_status": {"facebook_posted": {"status": facebook},
                            "website_published": {"status": website, "at": "2026-11-20 21:44:06"}}}


def _wp(**over):
    meta = {"ng_url_website": PAGE, "ng_linkedin_text": WORDING, "ng_episode_date": "2026-11-20"}
    meta.update(over)
    wp = Mock()
    wp.get_episode.return_value = {"meta": meta, "title": {"rendered": "T"}}
    return wp


def _client():
    client = Mock()
    client.find_post.return_value = None
    client.create_post.return_value = "1569875392870425_99"
    return client


def _steps(wp):
    return [(c.args[1], c.args[2]) for c in wp.update_step.call_args_list]


class PostText(unittest.TestCase):
    def test_link_is_retagged_and_the_sponsor_loses_its_at(self):
        text = fp.message_from_wording(WORDING, PAGE, "Edsby")
        self.assertIn("transcript: " + fp.tag_link(PAGE) + "\n", text)
        self.assertNotIn("linkedin", text)
        self.assertIn("Brought to you by Edsby,", text)
        self.assertTrue(text.endswith("#education #edtech #K12"))

    def test_every_post_opens_with_today_once(self):
        self.assertTrue(fp.message_from_wording("A lawsuit says so.", PAGE).startswith("Today: A lawsuit"))
        for opening in ("Today: A lawsuit says so.", "Today in edtech:\n\nA lawsuit says so."):
            self.assertTrue(fp.message_from_wording(opening, PAGE).startswith(opening))

    def test_no_wording_or_no_page_fails_loudly(self):
        with self.assertRaises(fp.FacebookPostError):
            fp.message_from_wording("", PAGE)
        with self.assertRaises(fp.FacebookPostError):
            fp.message_from_wording("x", "")

    def test_the_sponsor_address_goes_under_the_sponsor_line(self):
        address = "https://www.facebook.com/edsby"
        plain = fp.message_from_wording(WORDING, PAGE, "Edsby")
        text = fp.add_sponsor_address(plain, "Edsby", address)
        self.assertIn("for K\u201112.\n" + address + "\n\n#education", text)
        self.assertEqual(fp.add_sponsor_address(text, "Edsby", address), text)
        for message, name, url in ((plain, "Edsby", ""), (plain, "", address), ("Edsby ships.\n\nNo sponsor line.\n\n#K12", "Edsby", address)):
            self.assertEqual(fp.add_sponsor_address(message, name, url), message)

    def test_finding_a_post_made_for_the_page(self):
        self.assertTrue(fp.post_mentions_episode({"message": "see " + fp.tag_link(PAGE)}, PAGE))
        self.assertTrue(fp.post_mentions_episode({"attachments": {"data": [{"unshimmed_url": PAGE}]}}, PAGE))
        self.assertFalse(fp.post_mentions_episode({"message": PAGE.rstrip("/") + "-again/"}, PAGE))
        self.assertFalse(fp.post_mentions_episode({}, PAGE))


class Client(unittest.TestCase):
    def reply(self, status, body):
        return Mock(status_code=status, json=Mock(return_value=body))

    def test_create_sends_the_token_in_the_body_not_the_address(self):
        with patch.object(facebook_client.requests, "post", return_value=self.reply(200, {"id": "1_2"})) as post:
            self.assertEqual(FacebookClient("PAGE-TOKEN").create_post("1569875392870425", "m", PAGE), "1_2")
        self.assertNotIn("PAGE-TOKEN", post.call_args[0][0])
        self.assertEqual(post.call_args[1]["data"], {"message": "m", "link": PAGE, "access_token": "PAGE-TOKEN"})

    def test_errors_are_classified_and_never_carry_the_token(self):
        with patch.object(facebook_client.requests, "post", return_value=self.reply(400, {"error": {"code": 190, "message": "expired"}})):
            with self.assertRaises(FacebookError) as caught:
                FacebookClient("PAGE-TOKEN").create_post("1569875392870425", "m", PAGE)
        self.assertEqual((caught.exception.code, caught.exception.transient), (190, False))
        failure = facebook_client.requests.ConnectionError("https://x?access_token=PAGE-TOKEN")
        with patch.object(facebook_client.requests, "get", side_effect=failure):
            with self.assertRaises(FacebookError) as caught:
                FacebookClient("PAGE-TOKEN").find_post("1569875392870425", bool)
        self.assertTrue(caught.exception.transient)
        self.assertNotIn("PAGE-TOKEN", str(caught.exception))


class Due(unittest.TestCase):
    def test_due_once_the_page_is_live_after_switch_on(self):
        self.assertTrue(tick.facebook_post_due(_show(), _episode()))

    def test_not_when_off_old_or_not_ready(self):
        self.assertFalse(tick.facebook_post_due(_show(facebook={**FB, "enabled": False}), _episode()))
        self.assertFalse(tick.facebook_post_due(_show(facebook={**FB, "since": "2026-11-21 00:00:00"}), _episode()))
        self.assertFalse(tick.facebook_post_due(_show(), _episode(website="pending")))
        self.assertFalse(tick.facebook_post_due(_show(), _episode(state="draft")))

    def test_finished_or_failed_steps_wait_for_a_manual_request(self):
        for status in ("done", "degraded", "failed"):
            self.assertFalse(tick.facebook_post_due(_show(), _episode(facebook=status)))
        forced = _show(pending_actions=[{"id": "a", "action": "post_facebook", "status": "pending", "episode_date": "2026-11-20"}])
        self.assertTrue(tick.facebook_post_due(forced, _episode(facebook="failed")))


class Posting(unittest.TestCase):
    def run_post(self, wp=None, client=None, show=None, pending=(), now=NOW, record=RECORD):
        wp = wp or _wp()
        client = client or _client()
        with patch.object(tick, "notify_failure") as notify, patch.object(tick, "FacebookClient", return_value=client):
            tick.post_episode_to_facebook(wp, record, {}, show or _show(), _episode(), list(pending), now=now)
        return wp, client, notify

    def test_posts_the_linkedin_wording_once_and_records_it(self):
        wp, client, notify = self.run_post()
        page_id, message, link = client.create_post.call_args[0]
        self.assertEqual((page_id, link), ("1569875392870425", fp.tag_link(PAGE)))
        self.assertIn("Brought to you by Edsby,", message)
        self.assertEqual(_steps(wp), [("facebook_posted", "in_progress"), ("facebook_posted", "done")])
        wp.update_episode_meta.assert_any_call(700, {"ng_facebook_post_id": "1569875392870425_99", "ng_facebook_attempt": ""})
        notify.assert_not_called()

    def test_the_show_sponsor_address_reaches_the_post(self):
        _, client, _ = self.run_post(show=_show(facebook={**FB, "sponsor_url": "https://www.facebook.com/edsby"}))
        self.assertIn("K\u201112.\nhttps://www.facebook.com/edsby\n", client.create_post.call_args[0][1])

    def test_writes_its_own_wording_when_there_is_no_linkedin_post(self):
        with patch.object(tick, "linkedin_text", return_value="Hello \\(there\\) {hashtag|\\#|K12} " + PAGE) as write:
            wp, client, _ = self.run_post(wp=_wp(ng_linkedin_text=""))
        self.assertEqual(write.call_args[1]["network"], "Facebook")
        self.assertEqual(client.create_post.call_args[0][1], "Today: Hello (there) #K12 " + fp.tag_link(PAGE))

    def test_yesterdays_today_is_not_reused(self):
        with patch.object(tick, "linkedin_text", return_value="Fresh " + PAGE) as write:
            self.run_post(pending=[{"id": "a"}], now=NOW + timedelta(days=1))
        write.assert_called_once()

    def test_an_existing_or_recorded_post_is_adopted_not_repeated(self):
        client = _client()
        client.find_post.return_value = {"id": "1_5"}
        wp, client, _ = self.run_post(client=client)
        client.create_post.assert_not_called()
        self.assertEqual(_steps(wp), [("facebook_posted", "done")])
        wp, client, _ = self.run_post(wp=_wp(ng_facebook_post_id="1_5"))
        client.find_post.assert_not_called()
        client.create_post.assert_not_called()

    def test_search_failure_after_an_earlier_attempt_does_not_post(self):
        client = _client()
        client.find_post.side_effect = FacebookError("boom", status=403)
        wp, client, notify = self.run_post(wp=_wp(ng_facebook_attempt="2026-11-20T21:40:00+00:00"), client=client)
        client.create_post.assert_not_called()
        self.assertEqual(_steps(wp)[-1][1], "failed")
        notify.assert_called_once()

    def test_a_refusal_fails_and_clears_the_attempt(self):
        client = _client()
        client.create_post.side_effect = FacebookError("no", status=400, code=190)
        wp, client, notify = self.run_post(client=client)
        self.assertEqual(_steps(wp)[-1][1], "failed")
        wp.update_episode_meta.assert_any_call(700, {"ng_facebook_attempt": ""})
        self.assertIn("Connect again", wp.update_step.call_args[1]["note"])

    def test_an_unconfirmed_post_is_never_retried_automatically(self):
        client = _client()
        client.create_post.side_effect = FacebookError("timed out", transient=True)
        wp, client, notify = self.run_post(client=client)
        self.assertEqual(_steps(wp)[-1][1], "failed")
        self.assertNotIn(unittest.mock.call(700, {"ng_facebook_attempt": ""}), wp.update_episode_meta.call_args_list)
        notify.assert_called_once()

    def test_a_transient_lookup_failure_retries_later(self):
        client = _client()
        client.find_post.side_effect = FacebookError("busy", status=500, transient=True)
        wp, client, notify = self.run_post(client=client)
        client.create_post.assert_not_called()
        self.assertEqual(_steps(wp), [("facebook_posted", "pending")])
        notify.assert_not_called()

    def test_no_page_no_connection_or_an_old_episode_fail_plainly(self):
        for kwargs in ({"show": _show(facebook={**FB, "page_id": ""})}, {"record": None}, {"now": NOW + timedelta(hours=13)}):
            wp, client, notify = self.run_post(**kwargs)
            client.create_post.assert_not_called()
            self.assertEqual(_steps(wp)[-1][1], "failed")
            notify.assert_called_once()


class ConnectionWarning(unittest.TestCase):
    def warn(self, record, now):
        memory = Mock()
        memory.already_sent.return_value = False
        with patch.object(tick, "send_notice", return_value=True) as send:
            tick.warn_facebook_connection({}, record, FB["page_id"], memory=memory, now=now)
        return send

    def test_warns_when_access_is_about_to_run_out_or_is_missing(self):
        ends = NOW.timestamp() + 5 * 86400
        record = {"pages": {FB["page_id"]: {"access_token": "t", "expires_at": 0, "data_access_expires_at": ends}}}
        self.warn(record, NOW.timestamp()).assert_called_once()
        self.warn(None, NOW.timestamp()).assert_called_once()
        self.warn(record, NOW.timestamp() - 60 * 86400).assert_not_called()


if __name__ == "__main__":
    unittest.main()
