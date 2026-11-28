"""Publishing to Captivate: the episode is created a little ahead, given its ad slot with the Bulk Ad Editor's call, and only
counted as done once it is live. A retry finishes the same episode and never creates a second one."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

import alert_memory
import audio_replacement
import captivate_client as cc
import republish_metadata
import tick

SHOW_ID = "f40bbab2-a721-4bec-9de7-aa82b5488060"
MEDIA = "75f0b334-fc7c-42fd-9748-b11613ddda00"
EPISODE = "acf5ad59-baae-4ce4-bdd9-dd60606e2a8e"
TITLE = "Bromcom Breach Exposes 355K School Emails"

GOOD = [{"id": "a", "type": "post", "slot_type": "dynamic", "total_ad_slots": 3, "subSlots": []}]
STATIC = [{"id": "a", "type": "post", "slot_type": "static", "total_ad_slots": 0,
           "subSlots": [{"media_id": "969c", "media_name": "Edsby 52s Ad Rev A"}]}]
EMPTY_PRE = {"id": "p", "type": "pre", "slot_type": "dynamic", "total_ad_slots": 0, "subSlots": []}
V2_SHOW = {"show": {"amie_version": 2, "default_post_roll_slots": 3, "time_zone": "America/Vancouver"}}
SHOW = {"id": 16, "name": "Net Gain Edtech", "captivate_show_id": SHOW_ID, "publish_mode": "immediate", "pending_actions": []}


def now_utc():
    return datetime.now(timezone.utc)


class FakeCaptivate:
    """Behaves as observed on 2026-11-27: a created episode has no slot until the bulk call; it reads Scheduled for a
    few reads and then Published."""

    def __init__(self, existing=(), reads_until_live=2, slots=None, patch_errors=(), patch_does_nothing=False, never_live=False):
        self.log = []
        self.episodes = {e["id"]: dict(e) for e in existing}
        self.slots = list(slots or [])
        self.reads_until_live = reads_until_live
        self.patch_errors = list(patch_errors)
        self.patch_does_nothing = patch_does_nothing
        self.never_live = never_live
        self.created_payloads = []

    def ensure_authenticated(self):
        pass

    def verify_account_timezone(self, show_id):
        pass

    def get_show(self, show_id):
        return V2_SHOW

    def list_episodes(self, show_id):
        return {"episodes": list(self.episodes.values())}

    def upload_media(self, show_id, data, filename):
        self.log.append("upload")
        return MEDIA

    def get_next_episode_number(self, show_id):
        return 47

    def create_episode(self, payload):
        self.log.append("create")
        self.created_payloads.append(payload)
        self.episodes[EPISODE] = {"id": EPISODE, "title": payload["title"], "media_id": payload["media_id"], "status": "Scheduled",
                                  "episode_number": payload["episode_number"], "published_date": payload["date"], "media_duration": 267.99}
        return {"episode": {"id": EPISODE}}

    def get_episode(self, episode_id):
        record = self.episodes[episode_id]
        if record["status"] == "Scheduled" and not self.never_live:
            if self.reads_until_live <= 0:
                record["status"] = "Published"
            self.reads_until_live -= 1
        return {"episode": dict(record)}

    def get_media_slots(self, media_id):
        self.log.append("read-slots")
        return [dict(s) for s in self.slots]

    def set_post_roll_positions(self, show_id, episode_id, count):
        self.log.append("bulk-call")
        if self.patch_errors:
            raise self.patch_errors.pop(0)
        if not self.patch_does_nothing:
            self.slots.append(dict(GOOD[0], total_ad_slots=count))


class FakeWP:
    def __init__(self, meta=None):
        self.meta = {"ng_audio_attachment_id": 1, "ng_meta_captivate_title": TITLE, "ng_meta_captivate_notes": "<p>n</p>"}
        self.meta.update(meta or {})
        self.log = []

    def get_episode(self, episode_id):
        return {"id": episode_id, "meta": dict(self.meta), "title": {"rendered": TITLE}}

    def update_episode_meta(self, episode_id, fields):
        self.meta.update(fields)
        self.log.append(("meta", sorted(fields)))

    def get_attachment_url(self, attachment_id, original=False):
        return "https://x/a.mp3"

    def download_binary(self, url):
        return b"audio"


def publish(captivate, wp=None):
    """Runs the real publish with no real waiting; returns (episode number, wp, the alerts sent)."""
    wp = wp or FakeWP()
    with patch.object(tick, "convert_to_captivate_bitrate", side_effect=lambda b: b), \
         patch.object(tick.time, "sleep"), patch.object(cc.time, "sleep"), \
         patch.object(tick, "notify_failure") as notify:
        number = tick.publish_to_captivate(wp, captivate, SHOW, 800, {}, config={})
    return number, wp, notify


class SlotJudgementTests(unittest.TestCase):
    def test_the_wanted_shape_is_accepted(self):
        self.assertEqual(cc.slot_problems(GOOD, 3), [])

    def test_the_static_house_ad_slot_is_reported(self):
        problems = cc.slot_problems(STATIC, 3)
        self.assertTrue(any("static, not dynamic" in p for p in problems))
        self.assertTrue(any("Edsby 52s Ad Rev A" in p for p in problems))

    def test_two_post_roll_slots_are_reported(self):
        self.assertTrue(any("2 post-roll slots" in p for p in cc.slot_problems(GOOD + GOOD, 3)))

    def test_a_wrong_position_count_is_reported(self):
        self.assertTrue(any("1 ad positions, expected 3" in p for p in cc.slot_problems([dict(GOOD[0], total_ad_slots=1)], 3)))

    def test_a_pre_roll_that_could_play_an_ad_is_reported(self):
        pre = {"type": "pre", "slot_type": "dynamic", "total_ad_slots": 2, "subSlots": []}
        self.assertTrue(any("pre-roll" in p for p in cc.slot_problems(GOOD + [pre], 3)))

    def test_the_empty_pre_roll_the_dashboard_adds_is_accepted(self):
        self.assertEqual(cc.slot_problems(GOOD + [EMPTY_PRE], 3), [])

    def test_no_slots_at_all_is_reported(self):
        self.assertEqual(cc.slot_problems([], 3), ["it has no ad slots at all"])

    def test_only_a_v2_show_is_given_slots(self):
        self.assertEqual(cc.v2_post_roll_count(V2_SHOW), 3)
        self.assertEqual(cc.v2_post_roll_count({"amie_version": 1, "default_post_roll_slots": 3}), 0)
        self.assertEqual(cc.v2_post_roll_count(Mock()), 0)


class EnsureSlotTests(unittest.TestCase):
    def _ensure(self, captivate):
        captivate.episodes.setdefault(EPISODE, {"id": EPISODE, "media_id": MEDIA, "status": "Published"})
        return cc.ensure_ad_slots(captivate, SHOW_ID, EPISODE, 3, sleep=lambda s: None)

    def test_an_episode_with_no_slot_gets_one_after_a_read(self):
        captivate = FakeCaptivate()
        self.assertEqual(self._ensure(captivate), [])
        self.assertEqual(captivate.log, ["read-slots", "bulk-call", "read-slots"])

    def test_an_episode_that_already_has_the_slot_is_not_written(self):
        captivate = FakeCaptivate(slots=GOOD)
        self.assertEqual(self._ensure(captivate), [])
        self.assertNotIn("bulk-call", captivate.log)

    def test_the_empty_pre_roll_does_not_stop_the_post_roll_being_added(self):
        captivate = FakeCaptivate(slots=[EMPTY_PRE])
        self.assertEqual(self._ensure(captivate), [])
        self.assertEqual(captivate.log.count("bulk-call"), 1)

    def test_something_unexpected_already_there_is_reported_and_never_written_over(self):
        for slots in (STATIC, GOOD + GOOD, [dict(GOOD[0], total_ad_slots=1)], [dict(GOOD[0], total_ad_slots=0)]):
            captivate = FakeCaptivate(slots=slots)
            self.assertTrue(self._ensure(captivate))
            self.assertNotIn("bulk-call", captivate.log)

    def test_a_failed_call_is_tried_again_with_a_read_first(self):
        captivate = FakeCaptivate(patch_errors=[cc.CaptivateError("busy", 503)])
        self.assertEqual(self._ensure(captivate), [])
        self.assertEqual(captivate.log, ["read-slots", "bulk-call", "read-slots", "bulk-call", "read-slots"])

    def test_it_gives_up_after_the_last_try_and_says_why(self):
        captivate = FakeCaptivate(patch_errors=[cc.CaptivateError("refused (403)", 403)] * 10)
        problems = self._ensure(captivate)
        self.assertIn("refused (403)", problems[0])
        self.assertEqual(captivate.log.count("bulk-call"), len(cc.SLOT_ATTEMPT_WAITS))

    def test_the_tries_fit_inside_the_lead_before_the_publish_time(self):
        self.assertLess(sum(cc.SLOT_ATTEMPT_WAITS), tick.CAPTIVATE_LEAD_SECONDS)


class ClientCallTests(unittest.TestCase):
    def test_the_bulk_call_matches_what_was_proven_live(self):
        client = cc.CaptivateClient("u", "t")
        client._request = Mock(return_value={})
        client.set_post_roll_positions(SHOW_ID, EPISODE, 3)
        client._request.assert_called_once_with("PATCH", f"/shows/{SHOW_ID}/dynamic/slots", retry=False,
                                                json={"episodes": [{"episodeId": EPISODE, "post": {"totalAdSlots": 3}}]})

    def test_creating_an_episode_is_never_re_sent_by_itself(self):
        client = cc.CaptivateClient("u", "t")
        client.session.request = Mock(side_effect=requests.exceptions.Timeout("lost"))
        with self.assertRaises(cc.CaptivateError):
            client.create_episode({"title": "x"})
        self.assertEqual(client.session.request.call_count, 1)


class PublishTests(unittest.TestCase):
    def test_a_new_episode_is_created_ahead_given_its_slot_and_waited_for(self):
        captivate = FakeCaptivate()
        before = now_utc()
        number, wp, notify = publish(captivate)
        self.assertEqual(number, 47)
        payload = captivate.created_payloads[0]
        self.assertNotIn("slots", payload)
        self.assertNotIn("dashboard", payload)
        self.assertEqual(payload["status"], "Published")
        dated = datetime.strptime(payload["date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=cc.CAPTIVATE_ACCOUNT_TIMEZONE)
        self.assertTrue(timedelta(seconds=110) <= dated - before <= timedelta(seconds=130), dated - before)
        self.assertEqual([c for c in captivate.log if c != "read-slots"], ["upload", "create", "bulk-call"])
        self.assertEqual(captivate.episodes[EPISODE]["status"], "Published")
        self.assertEqual(wp.meta["ng_url_captivate"], f"https://player.captivate.fm/episode/{EPISODE}")
        self.assertEqual(wp.meta["ng_audio_seconds"], 267)
        notify.assert_not_called()

    def test_the_address_is_saved_before_anything_that_could_fail(self):
        captivate = FakeCaptivate(never_live=True)
        wp = FakeWP()
        with patch.object(tick, "LIVE_WAIT_AFTER_RELEASE_SECONDS", -3600), self.assertRaises(RuntimeError):
            publish(captivate, wp)
        self.assertIn("ng_url_captivate", wp.meta)

    def test_a_second_run_finishes_the_same_episode_and_creates_nothing(self):
        captivate = FakeCaptivate(never_live=True)
        wp = FakeWP()
        with patch.object(tick, "LIVE_WAIT_AFTER_RELEASE_SECONDS", -3600), self.assertRaises(RuntimeError):
            publish(captivate, wp)
        captivate.never_live = False
        publish(captivate, wp)
        self.assertEqual(captivate.log.count("create"), 1)
        self.assertEqual(captivate.log.count("upload"), 1)
        self.assertEqual(captivate.log.count("bulk-call"), 1)

    def test_an_episode_created_without_its_address_being_saved_is_found_by_title(self):
        stamp = now_utc().strftime("%Y-%m-%dT%H:%M:%S.000Z")
        captivate = FakeCaptivate(existing=[{"id": EPISODE, "title": TITLE, "status": "Published", "published_date": stamp,
                                             "media_id": MEDIA, "episode_number": 47}], slots=GOOD)
        number, wp, _ = publish(captivate)
        self.assertEqual(number, 47)
        self.assertNotIn("create", captivate.log)
        self.assertIn("ng_url_captivate", wp.meta)

    def test_drafts_older_episodes_and_other_titles_are_not_mistaken_for_it(self):
        stamp = now_utc().strftime("%Y-%m-%dT%H:%M:%S.000Z")
        episodes = [
            {"id": "d", "title": TITLE, "status": "Draft", "published_date": stamp},
            {"id": "o", "title": TITLE, "status": "Published", "published_date": "2026-01-01T10:00:00.000Z"},
            {"id": "t", "title": "[TEST - do not publish] " + TITLE, "status": "Published", "published_date": stamp},
        ]
        self.assertIsNone(cc.find_existing_episode(episodes, TITLE, now_utc()))
        self.assertIsNone(cc.find_existing_episode(episodes, "", now_utc()))

    def test_a_failed_slot_step_is_alerted_and_the_episode_still_goes_live(self):
        captivate = FakeCaptivate(patch_does_nothing=True)
        number, _, notify = publish(captivate)
        self.assertEqual(number, 47)
        self.assertEqual(captivate.episodes[EPISODE]["status"], "Published")
        self.assertEqual(notify.call_args.args[2], "captivate_ad_slots")
        self.assertIn("publishing it anyway", notify.call_args.args[3])

    def test_an_episode_that_never_goes_live_fails_the_step(self):
        with patch.object(tick, "LIVE_WAIT_AFTER_RELEASE_SECONDS", -3600):
            with self.assertRaisesRegex(RuntimeError, "still shows episode .* as Scheduled"):
                publish(FakeCaptivate(never_live=True))

    def test_waiting_polls_until_published(self):
        clock = [datetime(2026, 11, 30, 22, 0, tzinfo=timezone.utc)]
        naps = []

        def sleep(seconds):
            naps.append(seconds)
            clock[0] += timedelta(seconds=seconds)

        captivate = FakeCaptivate(existing=[{"id": EPISODE, "status": "Scheduled", "media_id": MEDIA}], reads_until_live=12)
        record = tick.wait_until_live(captivate, EPISODE, clock[0] + timedelta(seconds=120), sleep=sleep, clock=lambda: clock[0])
        self.assertEqual(record["status"], "Published")
        self.assertEqual(naps, [10] * 12)


class ReadBackCheckTests(unittest.TestCase):
    def _run(self, slots, show=V2_SHOW):
        captivate = FakeCaptivate(existing=[{"id": EPISODE, "media_id": MEDIA, "status": "Published"}], slots=slots)
        captivate.get_show = lambda show_id: show
        wp = FakeWP({"ng_url_captivate": f"https://player.captivate.fm/episode/{EPISODE}"})
        with patch.object(tick, "notify_failure") as notify:
            ok = tick.check_new_episode_ad_slots(wp, captivate, {}, SHOW, 800)
        self.assertNotIn("bulk-call", captivate.log)
        return ok, notify

    def test_correct_slots_raise_no_alert(self):
        ok, notify = self._run(GOOD)
        self.assertTrue(ok)
        notify.assert_not_called()

    def test_wrong_slots_alert_the_operator_with_the_details(self):
        ok, notify = self._run(STATIC)
        self.assertFalse(ok)
        self.assertEqual(notify.call_args.args[2], "captivate_ad_slots")
        self.assertIn("static", notify.call_args.args[3])
        self.assertIn("3 positions", notify.call_args.args[3])

    def test_a_show_not_on_v2_is_not_checked(self):
        ok, notify = self._run(STATIC, show={"show": {"amie_version": 1}})
        self.assertTrue(ok)
        notify.assert_not_called()


class MemoryCase(unittest.TestCase):
    def setUp(self):
        path = os.path.join(tempfile.mkdtemp(), "alerts.json")
        patcher = patch.object(alert_memory, "DEFAULT_PATH", path)
        patcher.start()
        self.addCleanup(patcher.stop)


def failed_episode(minutes_ago=10):
    at = (now_utc() - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S")
    uploaded = (now_utc() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
    return {"id": 800, "finalization": {"state": "finalized", "finalized_at": uploaded},
            "step_status": {"images_rendered": {"status": "done"}, "metadata_generated": {"status": "done"},
                            "captivate_published": {"status": "failed", "at": at}}}


RETRY_SHOW = dict(SHOW, site_timezone="UTC")


class RetryTests(MemoryCase):
    def test_a_failure_is_retried_after_two_minutes_not_on_the_next_pass(self):
        self.assertFalse(tick.captivate_publish_due(RETRY_SHOW, failed_episode(minutes_ago=1)))
        self.assertTrue(tick.captivate_publish_due(RETRY_SHOW, failed_episode(minutes_ago=3)))

    def test_it_stops_after_three_attempts_unless_asked_to_run_again(self):
        for _ in range(tick.MAX_CAPTIVATE_ATTEMPTS):
            tick.record_captivate_failure(800)
        self.assertFalse(tick.captivate_publish_due(RETRY_SHOW, failed_episode()))
        asked = dict(RETRY_SHOW, pending_actions=[{"id": "a", "action": "publish_captivate", "status": "pending"}])
        self.assertTrue(tick.captivate_publish_due(asked, failed_episode()))

    def test_each_failure_is_alerted_with_its_attempt_number(self):
        wp = Mock()
        messages = []
        with patch.object(tick, "publish_to_captivate", side_effect=RuntimeError("upload refused")), \
             patch.object(tick, "notify_failure", side_effect=lambda config, name, step, message: messages.append(message)):
            for _ in range(3):
                tick.publish_episode_to_captivate(wp, Mock(), Mock(), {}, SHOW, failed_episode())
        self.assertIn("Attempt 1 of 3. The pipeline will try again", messages[0])
        self.assertIn("Attempt 2 of 3", messages[1])
        self.assertIn("has stopped trying", messages[2])
        self.assertEqual(wp.update_step.call_args.args[:3], (800, "captivate_published", "failed"))

    def test_a_forced_run_on_a_published_episode_creates_nothing(self):
        captivate = FakeCaptivate(existing=[{"id": EPISODE, "title": TITLE, "media_id": MEDIA, "status": "Published", "episode_number": 47}], slots=GOOD)
        publish(captivate, FakeWP({"ng_url_captivate": f"https://player.captivate.fm/episode/{EPISODE}"}))
        for call in ("upload", "create", "bulk-call"):
            self.assertNotIn(call, captivate.log)


class WatchdogTests(MemoryCase):
    DUE = datetime(2026, 11, 30, 22, 0, tzinfo=timezone.utc)

    def _run(self, minutes, steps, episode_id=800):
        episode = {"id": episode_id, "episode_date": "2026-11-30", "step_status": {k: {"status": v} for k, v in steps.items()},
                   "finalization": {"state": "finalized", "finalized_at": "2026-11-30 22:00:00"}}
        with patch.object(tick, "notify_failure") as notify:
            tick.process_publish_watchdog({}, dict(SHOW, in_flight_episodes=[episode]), now=self.DUE + timedelta(minutes=minutes))
        return notify

    STUCK = {"images_rendered": "done", "captivate_published": "failed", "website_published": "pending"}
    OUT = {"images_rendered": "done", "captivate_published": "done", "website_published": "done"}

    def test_a_newscast_not_out_after_fifteen_minutes_is_reported_once(self):
        self._run(14, self.STUCK).assert_not_called()
        notify = self._run(16, self.STUCK)
        self.assertEqual(notify.call_args.args[2], "publish_watchdog")
        self.assertIn("Captivate is failed", notify.call_args.args[3])
        self.assertIn("website is pending", notify.call_args.args[3])
        self._run(30, self.STUCK).assert_not_called()

    def test_a_published_newscast_and_an_old_one_are_quiet(self):
        self._run(20, self.OUT).assert_not_called()
        self._run(60 * 25, self.STUCK).assert_not_called()


class WebsiteWaitsTests(unittest.TestCase):
    """The page and the email wait for the Captivate episode (2026-11-12: an email went out before the episode existed)."""

    def ready(self, captivate_status):
        steps = {"images_rendered": {"status": "done"}, "captivate_published": {"status": captivate_status}}
        return {"id": 800, "step_status": steps, "finalization": {"state": "finalized", "finalized_at": "2026-11-12 21:45:00"}}

    def test_it_waits_while_captivate_is_not_done(self):
        for status in ("pending", "in_progress", "failed"):
            self.assertFalse(tick.website_publish_due(SHOW, self.ready(status)))
        for status in ("done", "degraded"):
            self.assertTrue(tick.website_publish_due(SHOW, self.ready(status)))

    def test_a_show_with_no_captivate_connection_is_not_held(self):
        self.assertTrue(tick.website_publish_due({"publish_mode": "immediate"}, self.ready("pending")))


class LaterEditTests(unittest.TestCase):
    """An update to an episode, or new audio, is followed by the same slot check."""

    def captivate(self, slots, **kwargs):
        record = {"id": EPISODE, "media_id": MEDIA, "status": "Published", "title": "Old", "episode_number": 47,
                  "published_date": "2026-11-30T22:00:00.000Z"}
        fake = FakeCaptivate(existing=[record], slots=slots, **kwargs)
        fake.update_episode = lambda episode_id, payload: fake.episodes[episode_id].update(title=payload["title"], media_id=payload["media_id"])
        return fake

    META = {"ng_url_captivate": f"https://player.captivate.fm/episode/{EPISODE}", "ng_meta_captivate_title": "New", "ng_meta_captivate_notes": "n"}

    def test_a_title_update_with_good_slots_is_quiet(self):
        captivate = self.captivate(GOOD)
        with patch.object(republish_metadata, "notify_failure") as notify:
            outcome = republish_metadata.push_to_captivate(captivate, SHOW, self.META, {})
        self.assertEqual(outcome, "title now 'New'")
        notify.assert_not_called()
        self.assertNotIn("bulk-call", captivate.log)

    def test_a_title_update_that_leaves_a_static_slot_is_reported_and_alerted(self):
        with patch.object(republish_metadata, "notify_failure") as notify:
            outcome = republish_metadata.push_to_captivate(self.captivate(GOOD + STATIC), SHOW, self.META, {})
        self.assertIn("AD SLOT PROBLEM", outcome)
        self.assertEqual(notify.call_args.args[2], "captivate_ad_slots")

    def test_new_audio_with_no_slot_gets_one(self):
        captivate = self.captivate([])
        wp = Mock()
        wp.get_attachment_url.return_value = "https://x/b.mp3"
        record = {"new_attachment_id": 5, "destinations": {}}
        with patch.object(audio_replacement, "convert_to_captivate_bitrate", side_effect=lambda b: b), \
             patch.object(audio_replacement, "verify_captivate_swap", return_value=[]), \
             patch.object(audio_replacement.captivate_client, "episode_update_payload", return_value={"title": "Old", "media_id": MEDIA}):
            status, note, _ = audio_replacement.swap_captivate_audio(wp, captivate, SHOW, 800, self.META, record)
        self.assertEqual(status, "done")
        self.assertNotIn(audio_replacement.SLOT_WARNING, note)
        self.assertEqual(captivate.log.count("bulk-call"), 1)

    def test_a_slot_problem_after_new_audio_is_emailed(self):
        notify = Mock()
        wp = Mock()
        wp.get_episode.return_value = {"meta": {}}
        sh = dict(SHOW, audio_replacements=[{"episode_id": 800, "destinations": {"captivate": {"status": "pending"}, "youtube": {"status": "done"}}}])
        with patch.object(audio_replacement, "swap_captivate_audio", return_value=("done", f"{audio_replacement.SLOT_WARNING} static", {})):
            audio_replacement.process_audio_replacements(wp, Mock(), {}, sh, notify)
        self.assertEqual(notify.call_args.args[2], "captivate_ad_slots")


if __name__ == "__main__":
    unittest.main()
