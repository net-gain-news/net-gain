import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alert_memory
import script_hold
import tick

DRAFT = "word " * (tick.MIN_SCRIPT_WORDS + 50)


class FakeWP:
    """The episode's script step, draft and pending requests as the site holds them. `failing` names calls that time out."""

    def __init__(self, status="pending"):
        self.status = status
        self.draft = ""
        self.failing = set()
        self.actions = {}

    def _maybe_fail(self, name):
        if name in self.failing:
            raise TimeoutError(f"{name} timed out")

    def find_or_create_episode(self, *args):
        return {"id": 894, "meta": {"ng_step_status": {"script_generated": {"status": self.status}}}}

    def update_step(self, episode_id, step_key, status, note=""):
        self._maybe_fail(f"step:{status}")
        self.status = status

    def get_show(self, show_id):
        return {"meta": {}}

    def list_episodes_for_show(self, show_id):
        return []

    def update_episode_meta(self, episode_id, meta):
        self._maybe_fail("draft")
        self.draft = meta["ng_script_draft"]

    def update_action(self, show_id, action_id, status):
        self._maybe_fail("action")
        self.actions[action_id] = status


class RecordingAWrittenScriptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for target, name, value in (
            (script_hold, "DEFAULT_DIR", self.folder / "held"),
            (alert_memory, "DEFAULT_PATH", str(self.folder / "alerts.json")),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        generate = patch.object(tick, "generate_script_for_show", return_value=DRAFT)
        notify = patch.object(tick, "notify_failure")
        self.generate = generate.start()
        self.notify = notify.start()
        self.addCleanup(generate.stop)
        self.addCleanup(notify.stop)

    def run_pass(self, wp, *actions):
        show = {"id": 16, "name": "Show", "recording_days": [], "target_time": "", "pending_actions": list(actions)}
        with patch.object(tick, "script_generation_due", return_value=("2026-12-22", list(actions))):
            tick.process_script_generation(wp, None, {}, show)

    def test_a_timeout_marking_it_done_does_not_write_a_second_script(self):
        wp = FakeWP()
        wp.failing = {"step:done"}
        self.run_pass(wp)
        self.assertEqual(wp.status, "in_progress")  # not "failed"
        wp.failing = set()
        self.run_pass(wp)
        self.assertEqual((wp.status, self.generate.call_count), ("done", 1))
        self.assertIsNone(script_hold.held(894))

    def test_a_timeout_saving_the_draft_keeps_it_for_the_next_pass(self):
        wp = FakeWP()
        wp.failing = {"draft"}
        self.run_pass(wp)
        wp.failing = set()
        self.run_pass(wp)
        self.assertEqual((wp.draft, wp.status, self.generate.call_count), (DRAFT, "done", 1))

    def test_one_alert_however_many_passes_fail(self):
        wp = FakeWP()
        wp.failing = {"step:done"}
        for _ in range(3):
            self.run_pass(wp)
        self.assertEqual((self.notify.call_count, self.generate.call_count), (1, 1))

    def test_a_regenerate_click_still_writes_a_new_script(self):
        wp = FakeWP()
        wp.failing = {"step:done"}
        self.run_pass(wp)
        wp.failing = set()
        self.run_pass(wp, {"id": "new-click", "force": True})
        self.assertEqual(self.generate.call_count, 2)
        self.assertEqual(wp.actions, {"new-click": "done"})

    def test_a_regenerate_that_timed_out_recording_is_not_written_twice(self):
        wp = FakeWP(status="done")
        wp.failing = {"step:done"}
        click = {"id": "click-1", "force": True}
        self.run_pass(wp, click)
        wp.failing = set()
        self.run_pass(wp, click)
        self.assertEqual((wp.status, self.generate.call_count), ("done", 1))
        self.assertEqual(wp.actions, {"click-1": "done"})

    def test_a_timeout_closing_the_request_does_not_mark_the_script_failed(self):
        wp = FakeWP(status="done")
        wp.failing = {"action"}
        click = {"id": "click-1", "force": True}
        self.run_pass(wp, click)
        self.assertEqual(wp.status, "done")
        wp.failing = set()
        self.run_pass(wp, click)
        self.assertEqual((self.generate.call_count, wp.actions), (1, {"click-1": "done"}))

    def test_a_script_that_was_never_written_is_still_marked_failed_and_retried(self):
        wp = FakeWP()
        self.generate.side_effect = [RuntimeError("no script"), DRAFT]
        self.run_pass(wp)
        self.assertEqual(wp.status, "failed")
        self.run_pass(wp)
        self.assertEqual((wp.status, self.generate.call_count), ("done", 2))

    def test_without_a_local_copy_the_failure_is_reported_as_before(self):
        wp = FakeWP()
        wp.failing = {"draft"}
        with patch.object(script_hold, "hold", side_effect=OSError("disk full")):
            self.run_pass(wp)
        self.assertEqual(wp.status, "failed")

    def test_an_already_recorded_script_releases_the_copy(self):
        script_hold.hold(894, DRAFT)
        self.run_pass(FakeWP(status="done"))
        self.assertIsNone(script_hold.held(894))
        self.assertEqual(self.generate.call_count, 0)


class ScriptHoldTests(unittest.TestCase):
    def test_round_trip_keeps_non_ascii_text_and_a_bad_file_reads_as_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            text = "K\u201112 schools"
            script_hold.hold(5, text, ["a"], folder)
            self.assertEqual(script_hold.held(5, ["a"], folder), text)
            self.assertEqual(script_hold.held(5, (), folder), text)
            self.assertIsNone(script_hold.held(5, ["b"], folder))
            (Path(folder) / "5.json").write_text("{not json")
            self.assertIsNone(script_hold.held(5, (), folder))
            script_hold.release(5, folder)
            script_hold.release(5, folder)


if __name__ == "__main__":
    unittest.main()
