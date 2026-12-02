import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from run_lock import (FetchBusy, ShowBusy, clear_fetch_failure, fetch_backoff_remaining, fetch_lock, note_fetch_failed,
                      show_lock)


class ShowLockTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name

    def tearDown(self):
        self._dir.cleanup()

    def test_a_second_pass_on_the_same_show_is_turned_away(self):
        with show_lock(16, directory=self.dir):
            with self.assertRaises(ShowBusy) as caught:
                with show_lock(16, directory=self.dir):
                    self.fail("the second pass must not run")
        self.assertEqual(caught.exception.show_id, 16)

    def test_reports_how_long_the_holder_has_held_it(self):
        with show_lock(16, directory=self.dir):
            time.sleep(1.1)
            with self.assertRaises(ShowBusy) as caught:
                with show_lock(16, directory=self.dir):
                    pass
        self.assertGreaterEqual(caught.exception.held_seconds, 1.0)
        self.assertLess(caught.exception.held_seconds, 30)

    def test_the_lock_is_free_again_after_the_block_even_when_it_fails(self):
        with self.assertRaises(RuntimeError):
            with show_lock(16, directory=self.dir):
                raise RuntimeError("boom")
        with show_lock(16, directory=self.dir):
            pass

    def test_shows_lock_independently(self):
        with show_lock(16, directory=self.dir):
            with show_lock(17, directory=self.dir):
                pass

    def test_can_wait_for_a_pass_that_finishes(self):
        released = threading.Event()

        def hold():
            with show_lock(16, directory=self.dir):
                released.wait(timeout=5)

        thread = threading.Thread(target=hold)
        thread.start()
        time.sleep(0.3)
        threading.Timer(1.0, released.set).start()
        started = time.monotonic()
        with show_lock(16, wait_seconds=10, directory=self.dir):
            waited = time.monotonic() - started
        thread.join()
        self.assertGreater(waited, 0.5)
        self.assertLess(waited, 5)

    def test_gives_up_after_the_wait(self):
        with show_lock(16, directory=self.dir):
            started = time.monotonic()
            with self.assertRaises(ShowBusy):
                with show_lock(16, wait_seconds=1.5, directory=self.dir):
                    pass
            self.assertGreaterEqual(time.monotonic() - started, 1.4)


class FetchGateTests(unittest.TestCase):
    """One pass at a time asks the site what is due, and after a failure the next pass waits a little."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.dir = self._dir.name
        self.marker = os.path.join(self.dir, "context-failed-at")

    def tearDown(self):
        self._dir.cleanup()

    def test_a_second_pass_asking_at_the_same_time_is_turned_away(self):
        with fetch_lock(directory=self.dir):
            with self.assertRaises(FetchBusy):
                with fetch_lock(directory=self.dir):
                    self.fail("the second pass must not ask")

    def test_the_place_in_line_is_free_again_afterwards(self):
        with fetch_lock(directory=self.dir):
            pass
        with fetch_lock(directory=self.dir):
            pass

    def test_it_does_not_block_a_show_lock(self):
        with fetch_lock(directory=self.dir):
            with show_lock(16, directory=self.dir):
                pass

    def test_nothing_recorded_means_no_wait(self):
        self.assertEqual(fetch_backoff_remaining(self.marker, now=1000.0), 0.0)

    def test_after_a_failure_the_next_pass_waits_out_the_rest_of_the_minute(self):
        note_fetch_failed(self.marker, now=1000.0)
        self.assertAlmostEqual(fetch_backoff_remaining(self.marker, now=1020.0, seconds=60), 40.0)
        self.assertEqual(fetch_backoff_remaining(self.marker, now=1060.0, seconds=60), 0.0)
        self.assertEqual(fetch_backoff_remaining(self.marker, now=5000.0, seconds=60), 0.0)

    def test_a_success_clears_the_wait(self):
        note_fetch_failed(self.marker, now=1000.0)
        clear_fetch_failure(self.marker)
        self.assertEqual(fetch_backoff_remaining(self.marker, now=1001.0), 0.0)
        clear_fetch_failure(self.marker)  # clearing twice is harmless

    def test_a_clock_that_went_backwards_never_locks_the_pipeline_out(self):
        note_fetch_failed(self.marker, now=9000.0)
        self.assertEqual(fetch_backoff_remaining(self.marker, now=1000.0), 0.0)

    def test_an_unreadable_marker_means_no_wait(self):
        with open(self.marker, "w") as handle:
            handle.write("garbage")
        self.assertEqual(fetch_backoff_remaining(self.marker, now=1000.0), 0.0)

    def test_an_unwritable_marker_never_fails_a_pass(self):
        blocker = os.path.join(self.dir, "a-file")
        with open(blocker, "w"):
            pass
        note_fetch_failed(os.path.join(blocker, "x", "marker"), now=1.0)  # its parent is a file, so it cannot be written


if __name__ == "__main__":
    unittest.main()
