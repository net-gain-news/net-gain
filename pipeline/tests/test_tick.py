import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import MagicMock, Mock, patch

from tick import (
    append_notes_footer,
    record_audio_seconds,
    CAPTIVATE_ACCOUNT_TIMEZONE,
    YOUTUBE_PUBLISH_DELAY_MINUTES,
    _normalize_wp_text,
    build_final_youtube_description,
    build_youtube_upload_status,
    captivate_publish_due,
    check_finalizations,
    note_busy_show,
    process_show,
    refresh_in_flight,
    refresh_strip_when_live,
    run_phase,
    compute_captivate_date_field,
    compute_target_publish_moment,
    generate_metadata,
    resolve_youtube_processing,
    retry_youtube_thumbnail,
    script_generation_due,
    show_zone,
    verify_website_publish,
    website_publish_due,
    youtube_publish_due,
)


SITE_ZONE = "America/Vancouver"


def _site_local_at(seconds_ago):
    """A Net_Gain_Step_Status-style 'at' string (site-local, in the show's
    'site_timezone'), seconds_ago in the past."""
    moment = datetime.now(ZoneInfo(SITE_ZONE)) - timedelta(seconds=seconds_ago)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


class ScriptGenerationDueTests(unittest.TestCase):
    def test_pending_manual_action_wins_regardless_of_schedule(self):
        show = {
            "recording_days": [],
            "target_time": "",
            "pending_actions": [
                {"action": "generate_script", "status": "pending", "episode_date": "2026-09-05"}
            ],
        }
        now_local = datetime(2026, 9, 7, 3, 0, tzinfo=ZoneInfo("UTC"))  # a day not in recording_days
        episode_date, pending = script_generation_due(show, "2026-09-07", now_local)
        self.assertEqual(episode_date, "2026-09-05")
        self.assertEqual(len(pending), 1)

    def test_ignores_non_pending_actions(self):
        show = {
            "recording_days": [],
            "target_time": "",
            "pending_actions": [{"action": "generate_script", "status": "done", "episode_date": "2026-09-05"}],
        }
        now_local = datetime(2026, 9, 7, 3, 0, tzinfo=ZoneInfo("UTC"))
        episode_date, pending = script_generation_due(show, "2026-09-07", now_local)
        self.assertIsNone(episode_date)

    def test_due_on_recording_day_after_target_time(self):
        # 2026-09-07 is a Monday.
        show = {"recording_days": ["mon"], "target_time": "08:00", "pending_actions": []}
        now_local = datetime(2026, 9, 7, 9, 0, tzinfo=ZoneInfo("UTC"))
        episode_date, pending = script_generation_due(show, "2026-09-07", now_local)
        self.assertEqual(episode_date, "2026-09-07")
        self.assertEqual(pending, [])

    def test_not_due_before_target_time(self):
        show = {"recording_days": ["mon"], "target_time": "08:00", "pending_actions": []}
        now_local = datetime(2026, 9, 7, 7, 0, tzinfo=ZoneInfo("UTC"))
        episode_date, _ = script_generation_due(show, "2026-09-07", now_local)
        self.assertIsNone(episode_date)

    def test_not_due_on_a_non_recording_day(self):
        # 2026-09-08 is a Tuesday.
        show = {"recording_days": ["mon"], "target_time": "08:00", "pending_actions": []}
        now_local = datetime(2026, 9, 8, 9, 0, tzinfo=ZoneInfo("UTC"))
        episode_date, _ = script_generation_due(show, "2026-09-08", now_local)
        self.assertIsNone(episode_date)


class ScriptTimezoneShiftTests(unittest.TestCase):
    """A script target such as 16:12 America/New_York keeps that wall-clock time through the November shift to standard time."""

    SHOW = {
        "recording_days": ["mon", "tue", "wed", "thu", "fri"],
        "target_time": "16:12",
        "script_timezone": "America/New_York",
        "pending_actions": [],
    }

    def due_at(self, utc_moment):
        now_local = utc_moment.astimezone(show_zone(self.SHOW, "script_timezone"))
        episode_date, _ = script_generation_due(self.SHOW, now_local.date().isoformat(), now_local)
        return episode_date

    def test_due_at_4_12_pm_eastern_before_the_shift(self):
        # Fri 2026-10-30, EDT (UTC-4): 16:12 is 20:12 UTC.
        self.assertIsNone(self.due_at(datetime(2026, 10, 30, 20, 11, tzinfo=timezone.utc)))
        self.assertEqual(self.due_at(datetime(2026, 10, 30, 20, 12, tzinfo=timezone.utc)), "2026-10-30")

    def test_due_at_4_12_pm_eastern_after_the_shift(self):
        # Mon 2026-11-02, EST (UTC-5): 16:12 is 21:12 UTC, an hour later in UTC than the Friday before.
        self.assertIsNone(self.due_at(datetime(2026, 11, 2, 20, 30, tzinfo=timezone.utc)))
        self.assertEqual(self.due_at(datetime(2026, 11, 2, 21, 12, tzinfo=timezone.utc)), "2026-11-02")

    def test_a_different_zone_reads_the_same_clock_time_differently(self):
        show = dict(self.SHOW, script_timezone="America/Vancouver", target_time="13:12")
        moment = datetime(2026, 11, 2, 21, 12, tzinfo=timezone.utc)  # 13:12 PST
        now_local = moment.astimezone(show_zone(show, "script_timezone"))
        self.assertEqual(script_generation_due(show, now_local.date().isoformat(), now_local)[0], "2026-11-02")

    def test_scheduled_publish_keeps_its_local_hour_across_the_shift(self):
        # Finalized Sat 2026-10-31 18:00 UTC; 07:00 Eastern next occurrence is Sun 2026-11-01 07:00 EST = 12:00 UTC.
        show = {"publish_mode": "scheduled", "publish_time": "07:00", "publish_timezone": "America/New_York"}
        finalization = {"finalized_at": "2026-10-31 18:00:00"}
        self.assertEqual(
            compute_target_publish_moment(show, finalization),
            datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc),
        )

    def test_an_unknown_zone_name_fails_loudly(self):
        with self.assertRaises(Exception):
            show_zone({"script_timezone": "UTC-5"}, "script_timezone")


def _gmt_mysql(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


class GenerateMetadataTests(unittest.TestCase):
    def _fake_metadata(self):
        return {
            "captivate_title": "Title",
            "captivate_notes": "Notes",
            "aioseo_title": "SEO Title",
            "aioseo_description": "SEO description",
            "website_excerpt": "A short teaser.",
            "youtube_title": "YT Title",
            "youtube_description": "Today's real story.",
            "youtube_tags": ["tag1", "tag2"],
        }

    class FakeWP:
        def __init__(self, episode_meta):
            self._episode_meta = episode_meta
            self.updates = []
            self.steps = []

        def get_episode(self, episode_id):
            return {"meta": self._episode_meta}

        def update_episode_meta(self, episode_id, meta):
            self.updates.append((episode_id, meta))

        def update_step(self, episode_id, step, status):
            self.steps.append((episode_id, step, status))

    def test_stores_the_raw_ai_description_unmodified(self):
        # 2026-09-30: the footer (and the website link) are no longer baked
        # in here at all - both get assembled later, in
        # build_final_youtube_description(), at actual upload time. A show
        # with a configured footer must not see it touch the stored value.
        wp = self.FakeWP({"ng_episode_date": "2026-09-29", "ng_script_final": "script"})
        show = {"name": "Net Gain Edtech", "youtube_description_boilerplate": "Follow us: https://netgain.news/edtech"}

        with patch("tick.generate_metadata_for_episode", return_value=self._fake_metadata()):
            generate_metadata(wp, client=None, show=show, episode_id=149)

        _, meta = wp.updates[0]
        self.assertEqual(meta["ng_meta_youtube_description"], "Today's real story.")


class CheckFinalizationsTests(unittest.TestCase):
    """Only episodes recorded under the retired 90-second upload countdown can still be 'counting_down'."""

    class FakeWP:
        def __init__(self):
            self.updates = []

        def update_episode_meta(self, episode_id, meta):
            self.updates.append((episode_id, meta))

    def test_settles_an_episode_left_in_the_retired_countdown(self):
        wp = self.FakeWP()
        show = {
            "name": "Net Gain Edtech",
            "in_flight_episodes": [
                {"id": 42, "finalization": {"state": "counting_down", "countdown_started_at": "2026-10-20 20:00:00", "countdown_seconds": 90}}
            ],
        }

        self.assertTrue(check_finalizations(wp, show))

        episode_id, meta = wp.updates[0]
        self.assertEqual(episode_id, 42)
        self.assertEqual(meta["ng_finalization"]["state"], "finalized")
        self.assertTrue(meta["ng_finalization"]["finalized_at"])

    def test_leaves_every_other_state_alone(self):
        wp = self.FakeWP()
        show = {
            "name": "Net Gain Edtech",
            "in_flight_episodes": [
                {"id": 1, "finalization": {"state": "finalized", "finalized_at": "2026-11-02 21:40:00"}},
                {"id": 2, "finalization": {"state": "pending"}},
                {"id": 3, "finalization": None},
            ],
        }

        self.assertFalse(check_finalizations(wp, show))
        self.assertEqual(wp.updates, [])


class ComputeTargetPublishMomentTests(unittest.TestCase):
    def test_immediate_mode_returns_finalized_at(self):
        finalized_at = datetime(2026, 9, 7, 20, 0, tzinfo=timezone.utc)
        show = {"publish_mode": "immediate"}
        finalization = {"finalized_at": _gmt_mysql(finalized_at)}
        self.assertEqual(compute_target_publish_moment(show, finalization), finalized_at)

    def test_scheduled_same_day_when_finalized_before_publish_time(self):
        # 09:00 UTC = 05:00 Eastern (EDT, UTC-4) - before 07:00 Eastern, so the
        # target should be that same Eastern calendar day, not roll to the next.
        finalized_at = datetime(2026, 9, 7, 9, 0, tzinfo=timezone.utc)
        show = {"publish_mode": "scheduled", "publish_timezone": "America/New_York", "publish_time": "07:00"}
        finalization = {"finalized_at": _gmt_mysql(finalized_at)}

        target = compute_target_publish_moment(show, finalization)

        expected = datetime(2026, 9, 7, 7, 0, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(target.astimezone(timezone.utc), expected.astimezone(timezone.utc))

    def test_scheduled_next_day_when_finalized_after_publish_time(self):
        # Spec Section 8.2's own example: records Pacific afternoon, publishes
        # 7am Eastern the NEXT day. 20:00 UTC = 16:00 Eastern (EDT), already past 07:00.
        finalized_at = datetime(2026, 9, 7, 20, 0, tzinfo=timezone.utc)
        show = {"publish_mode": "scheduled", "publish_timezone": "America/New_York", "publish_time": "07:00"}
        finalization = {"finalized_at": _gmt_mysql(finalized_at)}

        target = compute_target_publish_moment(show, finalization)

        expected = datetime(2026, 9, 8, 7, 0, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(target.astimezone(timezone.utc), expected.astimezone(timezone.utc))


class CaptivateDateZoneTests(unittest.TestCase):
    def test_a_scheduled_moment_is_written_as_pacific_wall_clock(self):
        # Finalized 2026-11-03 21:38 UTC; the next 07:00 Eastern is 2026-11-04 12:00 UTC, which Captivate reads as 04:00
        # (Pacific standard time, UTC-8). 05:00 - the server's own Vancouver rules - made episodes 31 and 32 an hour late.
        show = {"publish_mode": "scheduled", "publish_time": "07:00", "publish_timezone": "America/New_York"}
        finalization = {"finalized_at": "2026-11-03 21:38:00"}
        before = datetime(2026, 11, 3, 22, 0, tzinfo=timezone.utc)
        self.assertEqual(compute_captivate_date_field(show, finalization, now=before), "2026-11-04 04:00:00")

    def test_nothing_is_created_on_captivate_when_the_zone_check_fails(self):
        from captivate_client import CaptivateError
        from tick import publish_to_captivate

        captivate = Mock()
        captivate.verify_account_timezone.side_effect = CaptivateError("zone changed")
        wp = Mock()
        with self.assertRaises(CaptivateError):
            publish_to_captivate(wp, captivate, {"name": "Edtech", "captivate_show_id": "abc"}, 678, {})
        captivate.upload_media.assert_not_called()
        captivate.create_episode.assert_not_called()


class ComputeCaptivateDateFieldTests(unittest.TestCase):
    """Regression coverage for a live bug (2026-09-12): Captivate's "date"
    field must be genuine Pacific wall-clock digits (this account's
    confirmed interpretation zone, per the prior single-show prototype's
    proven publish_episode.py), not UTC digits mislabeled. Sending UTC
    digits into a field Captivate reads as Pacific shifted the effective
    time forward by the UTC-Pacific offset (~7 hours in September), turning
    an intended immediate publish into a several-hours-future schedule -
    a live episode came back from Captivate as "scheduled" for the next day
    when it should have gone live immediately."""

    def test_immediate_mode_produces_pacific_wall_clock_one_minute_ahead(self):
        show = {"publish_mode": "immediate"}
        finalization = {}

        date_field = compute_captivate_date_field(show, finalization)

        parsed_as_pacific = datetime.strptime(date_field, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=CAPTIVATE_ACCOUNT_TIMEZONE
        )
        delta = parsed_as_pacific.astimezone(timezone.utc) - datetime.now(timezone.utc)
        # Should read as ~1 minute ahead (time to save the ad slot) when
        # interpreted as Pacific time - a wide but decisive tolerance window
        # that would fail hard if the field were mislabeled as UTC instead
        # (which would show as ~7 hours out).
        self.assertTrue(
            timedelta(seconds=30) < delta < timedelta(minutes=2),
            f"Expected ~1 minute ahead when read as Pacific time, got a "
            f"delta of {delta} - the field is likely mislabeled as the wrong timezone.",
        )

    def test_scheduled_mode_formats_the_target_moment_in_pacific(self):
        # 08:00 UTC on 2026-09-07 = 04:00 EDT (America/New_York, UTC-4 in September).
        finalized_at = datetime(2026, 9, 7, 8, 0, tzinfo=timezone.utc)
        show = {"publish_mode": "scheduled", "publish_timezone": "America/New_York", "publish_time": "07:00"}
        finalization = {"finalized_at": _gmt_mysql(finalized_at)}

        date_field = compute_captivate_date_field(show, finalization, now=datetime(2026, 9, 7, 9, 0, tzinfo=timezone.utc))

        # Target: 07:00 EDT same day (finalized before it) = 11:00 UTC = 04:00 PDT.
        self.assertEqual(date_field, "2026-09-07 04:00:00")


class CaptivatePublishDueTests(unittest.TestCase):
    def _episode(
        self, state="finalized", captivate_status="pending", finalized_seconds_ago=3600, images_status="done"
    ):
        finalized_at = _gmt_mysql(datetime.now(timezone.utc) - timedelta(seconds=finalized_seconds_ago))
        return {
            "id": 42,
            "finalization": {"state": state, "finalized_at": finalized_at},
            "step_status": {
                "captivate_published": {"status": captivate_status},
                "images_rendered": {"status": images_status},
            },
        }

    def test_not_due_when_images_not_yet_rendered(self):
        """Explicit human-operator requirement (2026-09-12): never publish
        before images are ready, checked here rather than left to fail
        confusingly against WordPress's own prerequisite enforcement."""
        show = {"publish_mode": "immediate", "pending_actions": []}
        episode = self._episode(images_status="pending")
        self.assertFalse(captivate_publish_due(show, episode))

    def test_due_when_images_degraded_not_just_done(self):
        """degraded (fallback image used) still counts as ready - Section 7's
        graceful fallback must never block publishing."""
        show = {"publish_mode": "immediate", "pending_actions": []}
        episode = self._episode(images_status="degraded")
        self.assertTrue(captivate_publish_due(show, episode))

    def test_not_due_when_not_finalized(self):
        show = {"publish_mode": "immediate", "pending_actions": []}
        episode = self._episode(state="pending")
        self.assertFalse(captivate_publish_due(show, episode))

    def test_due_when_finalized_and_immediate_mode(self):
        show = {"publish_mode": "immediate", "pending_actions": []}
        episode = self._episode()
        self.assertTrue(captivate_publish_due(show, episode))

    def test_not_due_again_once_already_published(self):
        show = {"publish_mode": "immediate", "pending_actions": []}
        episode = self._episode(captivate_status="done")
        self.assertFalse(captivate_publish_due(show, episode))

    def test_forced_action_bypasses_already_published_skip(self):
        show = {
            "publish_mode": "immediate",
            "pending_actions": [{"action": "publish_captivate", "status": "pending", "force": True}],
        }
        episode = self._episode(captivate_status="done")
        self.assertTrue(captivate_publish_due(show, episode))

    def test_not_due_when_scheduled_target_is_in_the_future(self):
        # publish_time set 2 hours ahead of right now, so the target is always in
        # the future regardless of what time this test happens to run.
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        show = {
            "publish_mode": "scheduled",
            "publish_timezone": "UTC",
            "publish_time": future.strftime("%H:%M"),
            "pending_actions": [],
        }
        episode = self._episode(finalized_seconds_ago=1)
        self.assertFalse(captivate_publish_due(show, episode))


class WebsitePublishDueTests(unittest.TestCase):
    def _episode(
        self, state="finalized", website_status="pending", finalized_seconds_ago=3600, images_status="done"
    ):
        finalized_at = _gmt_mysql(datetime.now(timezone.utc) - timedelta(seconds=finalized_seconds_ago))
        return {
            "id": 42,
            "finalization": {"state": state, "finalized_at": finalized_at},
            "step_status": {
                "website_published": {"status": website_status},
                "images_rendered": {"status": images_status},
            },
        }

    def test_not_due_when_not_finalized(self):
        show = {"publish_mode": "immediate"}
        episode = self._episode(state="pending")
        self.assertFalse(website_publish_due(show, episode))

    def test_not_due_when_images_not_yet_rendered(self):
        show = {"publish_mode": "immediate"}
        episode = self._episode(images_status="pending")
        self.assertFalse(website_publish_due(show, episode))

    def test_due_when_images_degraded_not_just_done(self):
        show = {"publish_mode": "immediate"}
        episode = self._episode(images_status="degraded")
        self.assertTrue(website_publish_due(show, episode))

    def test_due_when_finalized_and_immediate_mode(self):
        show = {"publish_mode": "immediate"}
        episode = self._episode()
        self.assertTrue(website_publish_due(show, episode))

    def test_not_due_again_once_already_published(self):
        show = {"publish_mode": "immediate"}
        episode = self._episode(website_status="done")
        self.assertFalse(website_publish_due(show, episode))

    def test_not_due_when_scheduled_target_is_in_the_future(self):
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        show = {"publish_mode": "scheduled", "publish_timezone": "UTC", "publish_time": future.strftime("%H:%M")}
        episode = self._episode(finalized_seconds_ago=1)
        self.assertFalse(website_publish_due(show, episode))


class YouTubePublishDueTests(unittest.TestCase):
    def _episode(
        self,
        state="finalized",
        youtube_status="pending",
        finalized_seconds_ago=3600,
        images_status="done",
        captivate_status="done",
        website_status="done",
        # Well past YOUTUBE_PUBLISH_DELAY_MINUTES by default, so existing
        # tests that don't care about the delay gate aren't affected by it.
        captivate_at_seconds_ago=3600,
        website_at_seconds_ago=3600,
    ):
        finalized_at = _gmt_mysql(datetime.now(timezone.utc) - timedelta(seconds=finalized_seconds_ago))
        return {
            "id": 42,
            "finalization": {"state": state, "finalized_at": finalized_at},
            "step_status": {
                "youtube_published": {"status": youtube_status},
                "images_rendered": {"status": images_status},
                "captivate_published": {"status": captivate_status, "at": _site_local_at(captivate_at_seconds_ago)},
                "website_published": {"status": website_status, "at": _site_local_at(website_at_seconds_ago)},
            },
        }

    def _show(self, publish_mode="immediate", pending_actions=None, youtube_channel_id="UC123"):
        return {
            "publish_mode": publish_mode,
            "pending_actions": pending_actions or [],
            "youtube_channel_id": youtube_channel_id,
            "site_timezone": SITE_ZONE,
        }

    def test_none_when_show_has_no_youtube_channel_connected(self):
        """A show with no YouTube connection is a valid, expected state
        (Section 6.3's connection is opt-in per show) - never "due", same as
        it never being in_flight per the class-rest-tick-context.php fix."""
        show = self._show(youtube_channel_id="")
        episode = self._episode()
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_none_when_not_finalized(self):
        show = self._show()
        episode = self._episode(state="pending")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_none_when_images_not_yet_rendered(self):
        show = self._show()
        episode = self._episode(images_status="pending")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_upload_when_images_degraded_not_just_done(self):
        show = self._show()
        episode = self._episode(images_status="degraded")
        self.assertEqual(youtube_publish_due(show, episode), "upload")

    def test_upload_when_finalized_and_due(self):
        show = self._show()
        episode = self._episode()
        self.assertEqual(youtube_publish_due(show, episode), "upload")

    def test_none_when_scheduled_target_is_in_the_future(self):
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        show = self._show(publish_mode="scheduled")
        show["publish_timezone"] = "UTC"
        show["publish_time"] = future.strftime("%H:%M")
        episode = self._episode(finalized_seconds_ago=1)
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_verify_when_already_in_progress(self):
        """in_progress always routes to verify, never upload - re-uploading an
        in-flight or already-uploaded video would publish a duplicate."""
        show = self._show()
        episode = self._episode(youtube_status="in_progress")
        self.assertEqual(youtube_publish_due(show, episode), "verify")

    def test_none_once_already_done(self):
        show = self._show()
        episode = self._episode(youtube_status="done")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_none_once_failed_with_no_force(self):
        """Unlike Captivate, a failed YouTube step does not auto-retry -
        SPEC's manual publish_youtube trigger is the only way back."""
        show = self._show()
        episode = self._episode(youtube_status="failed")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_forced_action_bypasses_done_skip(self):
        show = self._show(pending_actions=[{"action": "publish_youtube", "status": "pending", "force": True}])
        episode = self._episode(youtube_status="done")
        self.assertEqual(youtube_publish_due(show, episode), "upload")

    def test_forced_action_bypasses_failed_skip(self):
        show = self._show(pending_actions=[{"action": "publish_youtube", "status": "pending", "force": True}])
        episode = self._episode(youtube_status="failed")
        self.assertEqual(youtube_publish_due(show, episode), "upload")

    def test_none_when_captivate_not_yet_published(self):
        show = self._show()
        episode = self._episode(captivate_status="pending")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_none_when_website_not_yet_published(self):
        show = self._show()
        episode = self._episode(website_status="pending")
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_none_within_the_delay_window_after_the_later_of_the_two(self):
        # Website finished 1 minute ago - well inside the delay window.
        show = self._show()
        episode = self._episode(captivate_at_seconds_ago=600, website_at_seconds_ago=60)
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_upload_once_the_delay_window_after_the_later_of_the_two_has_passed(self):
        safely_past = (YOUTUBE_PUBLISH_DELAY_MINUTES + 1) * 60
        show = self._show()
        episode = self._episode(captivate_at_seconds_ago=3600, website_at_seconds_ago=safely_past)
        self.assertEqual(youtube_publish_due(show, episode), "upload")

    def test_delay_is_measured_from_the_later_of_captivate_or_website(self):
        # Captivate finished recently (inside the window); website finished
        # long ago - the gate must still wait on Captivate's own timestamp.
        show = self._show()
        episode = self._episode(captivate_at_seconds_ago=60, website_at_seconds_ago=3600)
        self.assertIsNone(youtube_publish_due(show, episode))

    def test_sequencing_gate_applies_even_when_forced(self):
        # The gate exists for a structural reason (a real website URL to put
        # in the description), not just scheduling - a forced manual trigger
        # must not be able to skip it.
        show = self._show(pending_actions=[{"action": "publish_youtube", "status": "pending", "force": True}])
        episode = self._episode(youtube_status="failed", website_status="pending")
        self.assertIsNone(youtube_publish_due(show, episode))


class BuildYouTubeUploadStatusTests(unittest.TestCase):
    def test_explicitly_declares_no_synthetic_media(self):
        # 2026-10-02: leaving this unset let YouTube auto-label real episodes
        # as AI-generated (confirmed on two live videos) - it has to be an
        # explicit False in the upload request itself, not left to default.
        status = build_youtube_upload_status({"is_test": False})
        self.assertIn("containsSyntheticMedia", status)
        self.assertIs(status["containsSyntheticMedia"], False)

    def test_privacy_public_for_a_real_show_unlisted_for_a_test_show(self):
        self.assertEqual(build_youtube_upload_status({"is_test": False})["privacyStatus"], "public")
        self.assertEqual(build_youtube_upload_status({"is_test": True})["privacyStatus"], "unlisted")

    def test_keeps_the_existing_made_for_kids_declaration(self):
        self.assertIs(build_youtube_upload_status({})["selfDeclaredMadeForKids"], False)


class BuildFinalYouTubeDescriptionTests(unittest.TestCase):
    def test_assembles_the_hook_link_footer_and_hashtags_in_order(self):
        result = build_final_youtube_description(
            "Today's real story.",
            "https://netgain.news/edtech/some-episode/",
            "Subscribe wherever you get your podcasts.",
            ["EdTechNews", "K12"],
        )
        expected = (
            "Today's real story.\n\n"
            "Full show notes and transcript: https://netgain.news/edtech/some-episode/\n\n"
            "Subscribe wherever you get your podcasts.\n\n"
            "#EdTechNews #K12"
        )
        self.assertEqual(result, expected)

    def test_the_also_today_list_comes_after_the_link(self):
        result = build_final_youtube_description(
            "Hook sentence.\n\nALSO TODAY\n\u2022 Google: a rally", "https://x.test/y", "Footer."
        )
        self.assertEqual(
            result,
            "Hook sentence.\n\nFull show notes and transcript: https://x.test/y\n\nALSO TODAY\n\u2022 Google: a rally\n\nFooter.",
        )

    def test_omits_the_link_block_entirely_when_url_is_blank(self):
        result = build_final_youtube_description("Today's real story.", "", "Follow us.")
        self.assertNotIn("Full show notes", result)
        self.assertEqual(result, "Today's real story.\n\nFollow us.")

    def test_omits_the_footer_entirely_when_blank(self):
        result = build_final_youtube_description(
            "Today's real story.", "https://netgain.news/edtech/x/", ""
        )
        self.assertNotIn("Subscribe", result)
        self.assertTrue(result.endswith("https://netgain.news/edtech/x/"))

    def test_handles_everything_missing_without_raising(self):
        self.assertEqual(build_final_youtube_description("", "", ""), "")

    def test_never_lets_the_ai_text_touch_the_url(self):
        # The URL must always be code-inserted on its own labeled line, never
        # concatenated so closely it could read as part of the AI's own text.
        result = build_final_youtube_description("Story.", "https://x.test/y", "")
        self.assertIn("Full show notes and transcript: https://x.test/y", result)

    def test_a_description_written_the_old_way_still_works(self):
        old = "One long paragraph about the whole episode, with several stories in it."
        self.assertEqual(
            build_final_youtube_description(old, "https://x.test/y", ""),
            old + "\n\nFull show notes and transcript: https://x.test/y",
        )


class YouTubeHashtagsForTests(unittest.TestCase):
    def test_the_shows_own_hashtags_come_first_then_topic_ones(self):
        from tick import youtube_hashtags_for
        entities = [{"kind": "topic", "slug": "cyberattacks"}, {"kind": "company", "slug": "google"}]
        got = youtube_hashtags_for({"youtube_hashtags": ["EdTechNews", "K12", "NetGainEdtech"]}, {"ng_entities": entities})
        self.assertEqual(got, ["EdTechNews", "K12", "NetGainEdtech", "cybersecurity"])

    def test_a_show_with_none_set_gets_only_topic_hashtags(self):
        from tick import youtube_hashtags_for
        self.assertEqual(youtube_hashtags_for({}, {"ng_entities": [{"kind": "topic", "slug": "k-12-ai-policy"}]}), ["AI"])

    def test_nothing_at_all_gives_nothing(self):
        from tick import youtube_hashtags_for
        self.assertEqual(youtube_hashtags_for({}, {}), [])

    def test_the_total_is_capped_at_six(self):
        from tick import youtube_hashtags_for
        show = {"youtube_hashtags": ["A", "B", "C", "D", "E"]}
        entities = [{"kind": "topic", "slug": s} for s in ("k-12-ai-policy", "cyberattacks", "e-rate-program")]
        self.assertEqual(len(youtube_hashtags_for(show, {"ng_entities": entities})), 6)


class ResolveYouTubeProcessingTests(unittest.TestCase):
    def _wp(self, access_token_response=None):
        wp = Mock()
        wp.get_youtube_access_token.return_value = access_token_response or {"access_token": "tok"}
        return wp

    def test_no_video_id_within_stall_window_does_nothing(self):
        wp = self._wp()
        meta = {
            "ng_youtube_video_id": "",
            "ng_youtube_upload_started_at": datetime.now(timezone.utc).isoformat(),
        }
        resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        wp.update_step.assert_not_called()

    def test_no_video_id_past_stall_window_raises(self):
        wp = self._wp()
        started = (datetime.now(timezone.utc) - timedelta(minutes=90)).isoformat()
        meta = {"ng_youtube_video_id": "", "ng_youtube_upload_started_at": started}
        with self.assertRaises(RuntimeError) as ctx:
            resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        self.assertIn("orphaned", str(ctx.exception))

    @patch("tick.yt")
    def test_video_no_longer_exists_raises(self, mock_yt):
        mock_yt.get_video_state.return_value = {"exists": False}
        wp = self._wp()
        meta = {"ng_youtube_video_id": "abc", "ng_youtube_upload_started_at": _gmt_mysql(datetime.now(timezone.utc))}
        with self.assertRaises(RuntimeError) as ctx:
            resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        self.assertIn("no longer exists", str(ctx.exception))

    @patch("tick.yt")
    def test_rejected_video_raises_with_reason(self, mock_yt):
        mock_yt.get_video_state.return_value = {
            "exists": True, "upload_status": "rejected", "rejection_reason": "duplicate",
        }
        wp = self._wp()
        meta = {"ng_youtube_video_id": "abc", "ng_youtube_upload_started_at": _gmt_mysql(datetime.now(timezone.utc))}
        with self.assertRaises(RuntimeError) as ctx:
            resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        self.assertIn("duplicate", str(ctx.exception))

    @patch("tick.yt")
    def test_still_processing_within_timeout_does_nothing(self, mock_yt):
        mock_yt.get_video_state.return_value = {"exists": True, "upload_status": "uploaded"}
        wp = self._wp()
        started = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        meta = {"ng_youtube_video_id": "abc", "ng_youtube_upload_started_at": started}
        resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        wp.update_step.assert_not_called()

    @patch("tick.yt")
    def test_still_processing_past_timeout_raises(self, mock_yt):
        mock_yt.get_video_state.return_value = {"exists": True, "upload_status": "uploaded"}
        wp = self._wp()
        started = (datetime.now(timezone.utc) - timedelta(minutes=150)).isoformat()
        meta = {"ng_youtube_video_id": "abc", "ng_youtube_upload_started_at": started}
        with self.assertRaises(RuntimeError) as ctx:
            resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        self.assertIn("in progress indefinitely", str(ctx.exception))

    @patch("tick.yt")
    def test_title_mismatch_raises_without_writing_url(self, mock_yt):
        mock_yt.get_video_state.return_value = {
            "exists": True, "upload_status": "processed", "title": "Wrong Title",
        }
        wp = self._wp()
        meta = {
            "ng_youtube_video_id": "abc",
            "ng_youtube_upload_started_at": _gmt_mysql(datetime.now(timezone.utc)),
            "ng_meta_youtube_title": "Correct Title",
        }
        with self.assertRaises(RuntimeError):
            resolve_youtube_processing(wp, {}, {"id": 1}, 42, meta)
        wp.update_episode_meta.assert_not_called()

    @patch("tick.yt")
    def test_processed_and_verified_writes_url_and_marks_done(self, mock_yt):
        mock_yt.get_video_state.return_value = {
            "exists": True, "upload_status": "processed", "title": "Correct Title",
        }
        mock_yt.watch_url.return_value = "https://www.youtube.com/watch?v=abc"
        wp = self._wp()
        meta = {
            "ng_youtube_video_id": "abc",
            "ng_youtube_upload_started_at": _gmt_mysql(datetime.now(timezone.utc)),
            "ng_meta_youtube_title": "Correct Title",
            "ng_youtube_thumbnail_error": "",
        }
        resolve_youtube_processing(wp, {}, {"id": 1, "name": "Net Gain Edtech"}, 42, meta)
        wp.update_episode_meta.assert_called_with(42, {"ng_url_youtube": "https://www.youtube.com/watch?v=abc"})
        wp.update_step.assert_called_with(42, "youtube_published", "done")

    @patch("tick.yt")
    def test_processed_with_thumbnail_error_resolves_to_degraded(self, mock_yt):
        mock_yt.get_video_state.return_value = {
            "exists": True, "upload_status": "processed", "title": "Correct Title",
        }
        mock_yt.watch_url.return_value = "https://www.youtube.com/watch?v=abc"
        wp = self._wp()
        meta = {
            "ng_youtube_video_id": "abc",
            "ng_youtube_upload_started_at": _gmt_mysql(datetime.now(timezone.utc)),
            "ng_meta_youtube_title": "Correct Title",
            "ng_youtube_thumbnail_error": "channel not phone-verified",
        }
        resolve_youtube_processing(wp, {}, {"id": 1, "name": "Net Gain Edtech"}, 42, meta)
        status_call = wp.update_step.call_args
        self.assertEqual(status_call.args[:2], (42, "youtube_published"))
        self.assertEqual(status_call.args[2], "degraded")


class VerifyWebsitePublishTests(unittest.TestCase):
    def test_raises_when_no_permalink_returned(self):
        with self.assertRaises(RuntimeError):
            verify_website_publish(None, {})

    @patch("tick.requests.get")
    def test_raises_on_non_200(self, mock_get):
        mock_get.return_value.status_code = 404
        with self.assertRaises(RuntimeError):
            verify_website_publish("https://example.com/shows/x/y/", {})

    @patch("tick.requests.get")
    def test_raises_when_title_missing_from_page(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.text = "<html><body>something else</body></html>"
        with self.assertRaises(RuntimeError):
            verify_website_publish("https://example.com/shows/x/y/", {"ng_meta_aioseo_title": "Expected Title"})

    @patch("tick.requests.get")
    def test_passes_when_title_present(self, mock_get):
        mock_get.return_value.status_code = 200
        mock_get.return_value.text = "<html><body>Expected Title</body></html>"
        verify_website_publish("https://example.com/shows/x/y/", {"ng_meta_aioseo_title": "Expected Title"})  # no raise

    @patch("tick.requests.get")
    def test_sends_custom_user_agent(self, mock_get):
        """Live incident (2026-09-12): the account's own WAF resets connections
        outright on requests' default User-Agent, with no HTTP response at all
        - confirmed live on this exact call. Every outbound call in this
        pipeline must use the custom UA, not just the two API clients' own
        sessions."""
        mock_get.return_value.status_code = 200
        mock_get.return_value.text = "<html></html>"
        verify_website_publish("https://example.com/shows/x/y/", {})
        _, kwargs = mock_get.call_args
        self.assertIn("NetGainStudio-Pipeline", kwargs.get("headers", {}).get("User-Agent", ""))

    @patch("tick.requests.get")
    def test_passes_when_page_has_texturized_apostrophe_and_escaped_ampersand(self, mock_get):
        """Live incident (2026-09-14): a real episode's stored title contained a
        straight apostrophe and a literal '&' - WordPress's wptexturize() (run
        on titles by default) converts the apostrophe to a curly quote on
        output, and the raw HTML always entity-encodes '&', so the live page's
        actual source read "Illuminate&#8217;s ... &amp; Chegg" even though the
        title was genuinely, correctly published. A raw substring check
        wrongly failed this as a verification error."""
        mock_get.return_value.status_code = 200
        mock_get.return_value.text = (
            "<title>Pupil Data Risks, Illuminate&#8217;s Final Order &amp; "
            "Chegg vs. Duolingo | Net Gain Edtech &#8211; Net Gain News</title>"
        )
        verify_website_publish(
            "https://netgain.news/shows/edtech/pupil-data-risks/",
            {"ng_meta_aioseo_title": "Pupil Data Risks, Illuminate's Final Order & Chegg vs. Duolingo | Net Gain Edtech"},
        )  # no raise


class NormalizeWpTextTests(unittest.TestCase):
    def test_unescapes_html_entities(self):
        self.assertEqual(_normalize_wp_text("Chegg &amp; Duolingo"), "Chegg & Duolingo")

    def test_collapses_smart_quotes_to_straight(self):
        self.assertEqual(_normalize_wp_text("Illuminate’s"), "Illuminate's")
        self.assertEqual(_normalize_wp_text("Illuminate&#8217;s"), "Illuminate's")

    def test_collapses_dashes_and_ellipsis(self):
        self.assertEqual(_normalize_wp_text("A – B — C…"), "A - B - C...")


class GetTickContextOnceTests(unittest.TestCase):
    """main() asks the site what is due from one pass at a time, and backs off for a minute after a failure."""

    def _patched(self, remaining=0.0):
        import tick
        return patch.multiple(
            tick,
            fetch_backoff_remaining=Mock(return_value=remaining),
            fetch_lock=MagicMock(),
            note_fetch_failed=Mock(),
            clear_fetch_failure=Mock(),
        ), tick

    def test_returns_the_shows_and_clears_any_earlier_failure(self):
        patches, tick = self._patched()
        with patches:
            wp = Mock()
            wp.get_tick_context.return_value = [{"id": 16}]
            self.assertEqual(tick.get_tick_context_once(wp), [{"id": 16}])
            tick.clear_fetch_failure.assert_called_once()
            tick.note_fetch_failed.assert_not_called()

    def test_steps_aside_without_asking_while_backing_off(self):
        patches, tick = self._patched(remaining=30.0)
        with patches:
            wp = Mock()
            self.assertIsNone(tick.get_tick_context_once(wp))
            wp.get_tick_context.assert_not_called()

    def test_steps_aside_when_another_pass_is_asking(self):
        import tick
        patches, tick = self._patched()
        with patches:
            tick.fetch_lock.side_effect = tick.FetchBusy(12.0)
            wp = Mock()
            self.assertIsNone(tick.get_tick_context_once(wp))
            wp.get_tick_context.assert_not_called()

    def test_a_failure_is_remembered_and_still_raised(self):
        patches, tick = self._patched()
        with patches:
            wp = Mock()
            wp.get_tick_context.side_effect = RuntimeError("no reply")
            with self.assertRaises(RuntimeError):
                tick.get_tick_context_once(wp)
            tick.note_fetch_failed.assert_called_once()
            tick.clear_fetch_failure.assert_not_called()


class YouTubeChaptersBlockTests(unittest.TestCase):
    CHAPTERS = [(0.0, "Today's headlines", 29.5), (30.0, "Story one", 75.0), (75.5, "Story two", 120.0)]

    def _call(self, config, meta, chapters=None, error=None):
        import tick
        wp = Mock()
        with patch.object(tick.audio_alignment, "chapters_for_episode", side_effect=error, return_value=chapters), \
                patch.object(tick, "ffmpeg_path", return_value="ffmpeg"):
            return wp, tick.youtube_chapters_block(wp, config, {"name": "Net Gain Edtech"}, 7, meta)

    def test_it_is_off_unless_switched_on(self):
        wp, text = self._call({}, {}, self.CHAPTERS)
        self.assertEqual(text, "")
        wp.update_episode_meta.assert_not_called()

    def test_chapters_are_worked_out_once_stored_and_formatted(self):
        wp, text = self._call({"YOUTUBE_CHAPTERS": True}, {}, self.CHAPTERS)
        self.assertEqual(text, "CHAPTERS\n0:00 Today's headlines\n0:30 Story one\n1:15 Story two")
        stored = wp.update_episode_meta.call_args[0][1]
        self.assertEqual(json.loads(stored["ng_chapters"])[1], [30.0, "Story one", 75.0])

    def test_stored_chapters_are_reused_without_working_them_out_again(self):
        import tick
        meta = {"ng_chapters": json.dumps([[0.0, "A", 19.0], [20.0, "B", 44.0], [45.0, "C", 90.0]])}
        with patch.object(tick.audio_alignment, "chapters_for_episode") as work:
            text = tick.youtube_chapters_block(Mock(), {"YOUTUBE_CHAPTERS": True}, {"name": "x"}, 7, meta)
        work.assert_not_called()
        self.assertTrue(text.startswith("CHAPTERS\n0:00 A"))

    def test_any_failure_means_no_chapters_and_a_note_never_an_error(self):
        wp, text = self._call({"YOUTUBE_CHAPTERS": True}, {}, error=RuntimeError("Speech-to-Text is not switched on"))
        self.assertEqual(text, "")
        self.assertIn("Speech-to-Text", wp.update_episode_meta.call_args[0][1]["ng_chapters_note"])


if __name__ == "__main__":
    unittest.main()


class RetryYouTubeThumbnailTests(unittest.TestCase):
    """Episode 317 (2026-10-07): thumbnails.set came back 403 seconds after upload, and succeeded when retried later."""

    def _wp(self):
        wp = Mock()
        wp.get_attachment_url.return_value = "https://x.test/a.jpg"
        wp.download_binary.return_value = b"jpegbytes"
        return wp

    @patch("tick.yt")
    def test_a_successful_retry_clears_the_stored_error(self, mock_yt):
        wp = self._wp()
        result = retry_youtube_thumbnail(wp, "svc", 42, "vid", {"ng_image_16x9_id": 7})
        self.assertEqual(result, "")
        mock_yt.set_thumbnail.assert_called_once()
        wp.update_episode_meta.assert_called_once_with(42, {"ng_youtube_thumbnail_error": ""})

    @patch("tick.yt")
    def test_a_failed_retry_keeps_the_error_and_leaves_the_stored_one_alone(self, mock_yt):
        mock_yt.set_thumbnail.side_effect = RuntimeError("403 forbidden")
        wp = self._wp()
        result = retry_youtube_thumbnail(wp, "svc", 42, "vid", {"ng_image_16x9_id": 7})
        self.assertIn("403 forbidden", result)
        wp.update_episode_meta.assert_not_called()

    @patch("tick.yt")
    def test_resolve_settles_done_when_the_retry_works_and_degraded_when_it_does_not(self, mock_yt):
        mock_yt.get_video_state.return_value = {"exists": True, "upload_status": "processed", "title": "T"}
        mock_yt.watch_url.return_value = "https://youtube.test/v"
        meta = {"ng_youtube_video_id": "vid", "ng_youtube_upload_started_at": datetime.now(timezone.utc).isoformat(),
                "ng_meta_youtube_title": "T", "ng_youtube_thumbnail_error": "403", "ng_image_16x9_id": 7}
        wp = self._wp()
        wp.get_youtube_access_token.return_value = {"access_token": "tok"}
        resolve_youtube_processing(wp, {}, {"id": 1, "name": "Show"}, 42, meta)
        wp.update_step.assert_called_with(42, "youtube_published", "done")

        mock_yt.set_thumbnail.side_effect = RuntimeError("still forbidden")
        wp.update_step.reset_mock()
        resolve_youtube_processing(wp, {}, {"id": 1, "name": "Show"}, 42, meta)
        self.assertEqual(wp.update_step.call_args[0][2], "degraded")


class RecordAudioSecondsTests(unittest.TestCase):
    class WP:
        def __init__(self):
            self.updates = []

        def update_episode_meta(self, episode_id, meta):
            self.updates.append((episode_id, meta))

    class Cap:
        def __init__(self, reply=None, error=None):
            self.reply, self.error = reply, error

        def get_episode(self, episode_id):
            if self.error:
                raise self.error
            return self.reply

    def test_stores_the_length_captivate_reports_in_whole_seconds(self):
        wp = self.WP()
        got = record_audio_seconds(wp, self.Cap({"episode": {"media_duration": 293.277}}), 7, "cap-1")
        self.assertEqual(got, 293)
        self.assertEqual(wp.updates, [(7, {"ng_audio_seconds": 293})])

    def test_accepts_a_list_wrapped_episode(self):
        wp = self.WP()
        self.assertEqual(record_audio_seconds(wp, self.Cap([{"media_duration": 288.157}]), 7, "c"), 288)

    def test_no_length_yet_writes_nothing_and_does_not_raise(self):
        wp = self.WP()
        self.assertEqual(record_audio_seconds(wp, self.Cap({"episode": {}}), 7, "c"), 0)
        self.assertEqual(record_audio_seconds(wp, self.Cap(error=RuntimeError("down")), 7, "c"), 0)
        self.assertEqual(wp.updates, [])


class AppendNotesFooterTests(unittest.TestCase):
    FOOT = '<p>Brought to you by the <a href="https://www.edsby.com/">Edsby</a> student success platform for K-12.</p>'

    def test_goes_on_its_own_line_after_the_notes(self):
        self.assertEqual(append_notes_footer("<p>Story one.</p>\n<p>Story two.</p>", self.FOOT),
                         "<p>Story one.</p>\n<p>Story two.</p>\n" + self.FOOT)

    def test_trailing_whitespace_is_not_doubled(self):
        self.assertEqual(append_notes_footer("<p>Story.</p>\n\n", self.FOOT), "<p>Story.</p>\n" + self.FOOT)

    def test_running_it_twice_changes_nothing(self):
        once = append_notes_footer("<p>Story.</p>", self.FOOT)
        self.assertEqual(append_notes_footer(once, self.FOOT), once)

    def test_a_blank_or_missing_footer_leaves_the_notes_alone(self):
        for footer in (None, "", "   \n"):
            self.assertEqual(append_notes_footer("<p>Story.</p>", footer), "<p>Story.</p>")

    def test_empty_notes_become_just_the_footer(self):
        self.assertEqual(append_notes_footer("", self.FOOT), self.FOOT)
        self.assertEqual(append_notes_footer(None, self.FOOT), self.FOOT)


class RecordAudioSecondsWaitTests(unittest.TestCase):
    """Production 2026-10-13: the first length Captivate reports (the upload, 298 s) is replaced seconds later by its
    processed copy with the post-roll (350 s, amie_status complete); the email must show the second."""

    class WP:
        def __init__(self):
            self.updates = []

        def update_episode_meta(self, episode_id, meta):
            self.updates.append((episode_id, meta))

    class Cap:
        def __init__(self, replies):
            self.replies = list(replies)
            self.reads = 0

        def get_episode(self, episode_id):
            self.reads += 1
            return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def test_waits_for_the_processed_copy_and_records_its_length(self):
        wp, naps = self.WP(), []
        cap = self.Cap([{"media_duration": 298.0, "amie_status": "processing"},
                        {"media_duration": 298.0, "amie_status": "processing"},
                        {"media_duration": 350.041, "amie_status": "complete"}])
        got = record_audio_seconds(wp, cap, 7, "c", wait_seconds=120, sleep=naps.append)
        self.assertEqual(got, 350)
        self.assertEqual(wp.updates, [(7, {"ng_audio_seconds": 350})])
        self.assertEqual(naps, [10, 10])

    def test_an_already_complete_episode_is_read_once_and_overwrites_an_older_value(self):
        wp, naps = self.WP(), []
        cap = self.Cap([{"media_duration": 350.041, "amie_status": "complete"}])
        self.assertEqual(record_audio_seconds(wp, cap, 7, "c", wait_seconds=120, sleep=naps.append), 350)
        self.assertEqual((cap.reads, naps), (1, []))

    def test_without_a_wait_a_still_processing_episode_is_recorded_provisionally(self):
        wp = self.WP()
        cap = self.Cap([{"media_duration": 298.0, "amie_status": "processing"}])
        self.assertEqual(record_audio_seconds(wp, cap, 7, "c"), 298)
        self.assertEqual(cap.reads, 1)

    def test_a_complete_status_before_the_processed_copy_exists_is_not_final(self):
        # Production 2026-10-20: 248 s (the upload) read as complete moments before the 299.99 s processed copy landed.
        wp, naps = self.WP(), []
        cap = self.Cap([{"media_duration": 248.0, "amie_status": "complete", "original_media_id": None},
                        {"media_duration": 299.99, "amie_status": "complete", "original_media_id": "orig-1"}])
        got = record_audio_seconds(wp, cap, 7, "c", wait_seconds=120, sleep=naps.append)
        self.assertEqual(got, 299)     # truncated: Captivate shows 4:59, not 5:00
        self.assertEqual(wp.updates, [(7, {"ng_audio_seconds": 299})])
        self.assertEqual(naps, [10])

    def test_gives_up_waiting_at_the_deadline_and_keeps_the_latest_read(self):
        wp = self.WP()
        cap = self.Cap([{"media_duration": 298.0, "amie_status": "processing"}])
        with patch("tick.time.monotonic", side_effect=[0, 0, 5, 200]):
            got = record_audio_seconds(wp, cap, 7, "c", wait_seconds=120, sleep=lambda s: None)
        self.assertEqual(got, 298)
