import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from unittest.mock import Mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import youtube_clips as yc

GOOD = {
    "title": "Waterbury Schools Confirm Ransomware Attempt Hits 1,500 Accounts",
    "hook": "Waterbury Public Schools confirms a ransomware attempt reached 1,500 of its 3,500 staff accounts. Police are investigating.",
    "tags": ["Waterbury Public Schools", "ransomware", "Connecticut", "school cybersecurity", "staff accounts"],
}
CHAPTERS = [(0.0, "Today's headlines", 29.5), (30.0, "Waterbury", 75.0), (75.5, "Albany", 120.0), (120.5, "Google", 150.0), (150.5, "Oak", 172.0)]
PARAS = ["Opening.", "Waterbury text", "Albany text", "Google text", "Oak text"]
PARAS_FOR_SCRIPT = [
    "Here is the latest from Net Gain Edtech. Today we cover two stories.",
    "Waterbury Public Schools says a cyberattack reached staff accounts.",
    "The New York State Assembly heard a full day of testimony today.",
    "The markets were good for edtech today. The Net Gain Edtech Index rose.",
    "What to watch tomorrow: a conference.",
    "That's Net Gain Edtech for Tuesday.",
]


class CopyTests(unittest.TestCase):
    def test_good_copy_has_no_problems(self):
        self.assertEqual(yc.clip_copy_problems(GOOD), {})

    def test_each_rule_is_enforced(self):
        self.assertIn("youtube_title", yc.clip_copy_problems(dict(GOOD, title="x" * 71)))
        self.assertIn("youtube_description", yc.clip_copy_problems(dict(GOOD, hook="Word " * 40 + "end.")))
        self.assertIn("youtube_description", yc.clip_copy_problems(dict(GOOD, hook=GOOD["hook"] + " https://x.test")))
        self.assertIn("tags", yc.clip_copy_problems(dict(GOOD, tags=["a", "b"])))
        self.assertIn("tags", yc.clip_copy_problems(dict(GOOD, tags=["a", "A", "b", "c", "d"])))
        self.assertIn("tags", yc.clip_copy_problems(dict(GOOD, tags=["#a", "b", "c", "d", "e"])))

    def test_a_breaking_attempt_is_regenerated_with_the_problem_fed_back(self):
        replies = [json.dumps(dict(GOOD, title="x" * 90)), json.dumps(GOOD)]
        calls = []

        def fake(**kwargs):
            calls.append(kwargs["user_content"])
            return replies.pop(0)

        copy = yc.generate_clip_copy(fake, "Net Gain Edtech", "Waterbury", "story text")
        self.assertEqual(copy["title"], GOOD["title"])
        self.assertEqual(len(calls), 2)
        self.assertIn("title is 90 characters", calls[1])

    def test_no_good_attempt_raises(self):
        with self.assertRaises(RuntimeError):
            yc.generate_clip_copy(lambda **k: json.dumps(dict(GOOD, title="x" * 90)), "Net Gain Edtech", "n", "t")


class DescriptionTests(unittest.TestCase):
    def test_hook_then_full_episode_link_then_website_footer_hashtags(self):
        text = yc.clip_description("A hook.", "https://youtu.be/abc", "https://netgain.news/x/", "FOOTER", ["EdTechNews", "K12", "NetGainEdtech", "K12Education", "Extra"])
        self.assertTrue(text.startswith("A hook.\n\nThis is one story from today's edtech newscast. Watch the full newscast: https://youtu.be/abc"))
        self.assertIn("Full show notes and transcript: https://netgain.news/x/", text)
        self.assertTrue(text.endswith("FOOTER\n\n#EdTechNews #K12 #NetGainEdtech #K12Education"))


class PlanTests(unittest.TestCase):
    def test_one_clip_per_news_story_not_the_opening(self):
        plan = yc.plan_clips(CHAPTERS, PARAS)
        self.assertEqual([p["story"] for p in plan], [1, 2, 3, 4])
        self.assertEqual(plan[0]["text"], "Waterbury text")
        self.assertEqual((plan[0]["start"], plan[0]["end"]), (30.0, 75.0))

    def test_a_story_too_short_or_too_long_is_left_out(self):
        chapters = [(0.0, "I", 29.5), (30.0, "short", 40.0), (40.5, "ok", 100.0), (100.5, "long", 400.0)]
        plan = yc.plan_clips(chapters, ["o", "a", "b", "c"])
        self.assertEqual([p["story"] for p in plan], [2])

    def test_at_most_four(self):
        chapters = [(0.0, "I", 29.5)] + [(30.0 + 50 * i, f"s{i}", 70.0 + 50 * i) for i in range(6)]
        self.assertEqual(len(yc.plan_clips(chapters, ["o"] + [f"p{i}" for i in range(6)])), 4)


class CutTests(unittest.TestCase):
    def test_cuts_with_fades_and_returns_the_bytes(self):
        seen = {}

        def run(cmd, capture_output):
            seen["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, stdout=b"mp3", stderr=b"")

        self.assertEqual(yc.cut_audio("in.mp3", 30.0, 75.0, "ffmpeg", run=run), b"mp3")
        cmd = seen["cmd"]
        self.assertEqual(cmd[cmd.index("-ss") + 1], "30.000")
        self.assertEqual(cmd[cmd.index("-t") + 1], "45.000")
        self.assertIn("afade=t=in", cmd[cmd.index("-af") + 1])
        self.assertIn("afade=t=out:st=44.700", cmd[cmd.index("-af") + 1])

    def test_a_failed_cut_raises(self):
        with self.assertRaises(RuntimeError):
            yc.cut_audio("in.mp3", 0, 20, "ffmpeg", run=lambda c, capture_output: subprocess.CompletedProcess(c, 1, stdout=b"", stderr=b"x"))


class QueueTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._dir.name, "q.json")

    def tearDown(self):
        self._dir.cleanup()

    def test_nothing_queued_by_default(self):
        self.assertIsNone(yc.queued_for(16, self.path))

    def test_queue_read_and_drop(self):
        yc.queue_episode(16, 797, "vid", self.path, now=1000.0)
        self.assertEqual(yc.queued_for(16, self.path, now=1100.0)["episode_id"], 797)
        self.assertIsNone(yc.queued_for(17, self.path, now=1100.0))
        yc.drop(16, self.path)
        self.assertIsNone(yc.queued_for(16, self.path, now=1100.0))

    def test_an_old_entry_is_ignored(self):
        yc.queue_episode(16, 797, "vid", self.path, now=1000.0)
        self.assertIsNone(yc.queued_for(16, self.path, now=1000.0 + yc.QUEUE_MAX_AGE_SECONDS + 1))

    def test_failures_are_counted_and_the_third_drops_the_entry(self):
        yc.queue_episode(16, 797, "vid", self.path, now=1000.0)
        self.assertEqual(yc.note_failure(16, self.path), 1)
        self.assertEqual(yc.note_failure(16, self.path), 2)
        self.assertIsNotNone(yc.queued_for(16, self.path, now=1001.0))
        self.assertEqual(yc.note_failure(16, self.path), 3)
        self.assertIsNone(yc.queued_for(16, self.path, now=1001.0))

    def test_a_success_clears_the_failure_count(self):
        yc.queue_episode(16, 797, "vid", self.path, now=1000.0)
        yc.note_failure(16, self.path)
        yc.note_failure(16, self.path)
        yc.clear_failures(16, self.path)
        self.assertEqual(yc.note_failure(16, self.path), 1)

    def test_a_damaged_file_reads_as_empty(self):
        with open(self.path, "w") as handle:
            handle.write("not json")
        self.assertIsNone(yc.queued_for(16, self.path))


class StoredClipsTests(unittest.TestCase):
    def test_reads_the_episodes_made_clips_and_ignores_junk(self):
        self.assertEqual(yc.stored_clips({"ng_youtube_clips": json.dumps([{"story": 1, "video_id": "a"}, {"story": 2}])}), [{"story": 1, "video_id": "a"}])
        self.assertEqual(yc.stored_clips({"ng_youtube_clips": "garbage"}), [])
        self.assertEqual(yc.stored_clips({}), [])


class ProcessStoryClipsTests(unittest.TestCase):
    """tick.process_story_clips: dark unless switched on, waits for the email and LinkedIn, makes one clip a pass."""

    def setUp(self):
        import tick
        self.tick = tick
        self._dir = tempfile.TemporaryDirectory()
        self.queue = os.path.join(self._dir.name, "q.json")
        self.audio_dir = tempfile.mkdtemp(dir=self._dir.name)
        from pathlib import Path
        self.patches = [
            unittest.mock.patch.object(yc, "QUEUE_PATH", Path(self.queue)),
            unittest.mock.patch.object(yc, "AUDIO_DIR", Path(self.audio_dir)),
            unittest.mock.patch.object(tick, "ffmpeg_path", return_value="ffmpeg"),
            unittest.mock.patch.object(tick, "render_still_video", return_value=("/tmp/none.mp4", 30)),
            unittest.mock.patch.object(tick, "build_youtube_upload_status", return_value={"privacyStatus": "public"}),
        ]
        for p in self.patches:
            p.start()
        self.show = {"id": 16, "name": "Net Gain Edtech", "youtube_channel_id": "UC1", "youtube_hashtags": ["EdTechNews"],
                     "youtube_description_boilerplate": "FOOTER", "kit": {"enabled": True}, "linkedin": {"enabled": True}}
        self.config = {"YOUTUBE_CLIPS_SHOWS": {16}}
        self.script = "\n\n".join(PARAS_FOR_SCRIPT)
        self.meta = {
            "ng_step_status": {"kit_emailed": {"status": "done"}, "linkedin_posted": {"status": "done"}},
            "ng_chapters": json.dumps([[0.0, "Today's headlines", 29.5], [30.0, "Waterbury", 75.0], [75.5, "Albany", 120.0]]),
            "ng_script_final": self.script, "ng_audio_attachment_id": 5, "ng_image_16x9_id": 6, "ng_url_website": "https://netgain.news/x/",
            "ng_youtube_clips": "",
        }
        self.wp = unittest.mock.Mock()
        self.wp.get_episode.return_value = {"meta": self.meta}
        self.wp.download_binary.return_value = b"bytes"
        self.wp.get_youtube_access_token.return_value = {"access_token": "tok"}
        yc.queue_episode(16, 797, "MAINVID", self.queue)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._dir.cleanup()

    def _run(self, config=None, upload_error=None):
        tick = self.tick
        yt_mock = unittest.mock.MagicMock()
        yt_mock.get_own_channel_id.return_value = "UC1"
        yt_mock.upload_video.side_effect = upload_error
        yt_mock.upload_video.return_value = "CLIPVID"
        yt_mock.watch_url.side_effect = lambda v: f"https://youtu.be/{v}"
        with unittest.mock.patch.object(tick, "yt", yt_mock), \
                unittest.mock.patch.object(tick.youtube_clips, "cut_audio", return_value=b"mp3"), \
                unittest.mock.patch.object(tick.youtube_clips, "generate_clip_copy", return_value=GOOD), \
                unittest.mock.patch.object(tick, "notify_failure") as notify:
            tick.process_story_clips(self.wp, unittest.mock.Mock(), config if config is not None else self.config, self.show)
        return yt_mock, notify

    def test_a_show_that_is_not_switched_on_does_nothing_and_asks_the_site_for_nothing(self):
        yt_mock, _ = self._run(config={"YOUTUBE_CLIPS_SHOWS": set()})
        self.wp.get_episode.assert_not_called()
        yt_mock.upload_video.assert_not_called()

    def test_nothing_queued_does_nothing_and_asks_the_site_for_nothing(self):
        yc.drop(16, self.queue)
        self._run()
        self.wp.get_episode.assert_not_called()

    def test_it_waits_while_the_email_or_linkedin_post_is_still_to_go(self):
        self.meta["ng_step_status"]["kit_emailed"]["status"] = "pending"
        yt_mock, _ = self._run()
        yt_mock.upload_video.assert_not_called()
        self.assertIsNotNone(yc.queued_for(16, self.queue))

    def test_it_makes_one_clip_a_pass_and_records_it(self):
        yt_mock, _ = self._run()
        self.assertEqual(yt_mock.upload_video.call_count, 1)
        stored = json.loads(self.wp.update_episode_meta.call_args[0][1]["ng_youtube_clips"])
        self.assertEqual([(c["story"], c["video_id"]) for c in stored], [(1, "CLIPVID")])
        self.assertEqual(stored[0]["title"], GOOD["title"])    # kept so an editor can change it
        snippet = yt_mock.upload_video.call_args[0][2]
        self.assertEqual(snippet["title"], GOOD["title"])
        self.assertIn("Watch the full newscast: https://youtu.be/MAINVID", snippet["description"])

    def test_a_story_already_made_is_skipped_and_the_queue_is_dropped_when_all_are_done(self):
        self.meta["ng_youtube_clips"] = json.dumps([{"story": 1, "video_id": "a"}, {"story": 2, "video_id": "b"}])
        yt_mock, _ = self._run()
        yt_mock.upload_video.assert_not_called()
        self.assertIsNone(yc.queued_for(16, self.queue))

    def test_an_episode_without_chapters_is_dropped(self):
        self.meta["ng_chapters"] = ""
        yt_mock, _ = self._run()
        yt_mock.upload_video.assert_not_called()
        self.assertIsNone(yc.queued_for(16, self.queue))

    def test_a_failed_pass_is_counted_and_the_third_tells_the_operator_once(self):
        for expected in (1, 2):
            _, notify = self._run(upload_error=RuntimeError("boom"))
            notify.assert_not_called()
            self.assertIsNotNone(yc.queued_for(16, self.queue))
        _, notify = self._run(upload_error=RuntimeError("boom"))
        notify.assert_called_once()
        self.assertIsNone(yc.queued_for(16, self.queue))


if __name__ == "__main__":
    unittest.main()


class DistinctFromEpisodeTitleTests(unittest.TestCase):
    EPISODE = "Parents in 8 States Sue Google Over Gemini AI in Schools"

    def test_a_near_repeat_of_the_episode_title_is_a_problem(self):
        copy = dict(GOOD, title="Parents Sue Google Over Gemini AI in K‑12 Classrooms")
        self.assertIn("youtube_title", yc.clip_copy_problems(copy, [self.EPISODE]))
        self.assertEqual(yc.clip_copy_problems(copy), {})

    def test_a_different_angle_passes(self):
        copy = dict(GOOD, title="Gemini in School Accounts: Parents Demand Opt-Out From Google")
        self.assertNotIn("youtube_title", yc.clip_copy_problems(copy, [self.EPISODE]))

    def test_the_retry_is_told_which_title_to_avoid_and_gets_the_rival_fed_back(self):
        replies = [json.dumps(dict(GOOD, title="Parents Sue Google Over Gemini AI in K‑12 Classrooms")), json.dumps(GOOD)]
        calls = []

        def fake(**kwargs):
            calls.append(kwargs["user_content"])
            return replies.pop(0)

        copy = yc.generate_clip_copy(fake, "Net Gain Edtech", "n", "t", avoid_titles=[self.EPISODE])
        self.assertEqual(copy["title"], GOOD["title"])
        self.assertIn(f"- {self.EPISODE}", calls[0])
        self.assertIn("too close to the existing title", calls[1])
