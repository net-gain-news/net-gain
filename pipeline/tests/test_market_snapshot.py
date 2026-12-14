import os
import sys
import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import edtech_index
import tick


def due_at(show, *when, zone="America/New_York"):
    moment = datetime(*when, tzinfo=ZoneInfo(zone))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz)

    with mock.patch.object(tick, "datetime", Clock):
        return tick.index_refresh_due(show)[0]


SHOW = {"index_sheet_url": "sheet", "index_last_refresh_date": "2026-12-11"}


class Schedule(unittest.TestCase):
    def test_without_settings_it_is_ten_past_four_new_york(self):
        hour, minute, zone = edtech_index.snapshot_schedule({})
        self.assertEqual((hour, minute, zone.key), (16, 10, "America/New_York"))

    def test_unreadable_settings_fall_back_to_the_default(self):
        hour, minute, zone = edtech_index.snapshot_schedule({"index_snapshot_time": "25:99", "index_snapshot_timezone": "Mars/Base"})
        self.assertEqual((hour, minute, zone.key), (16, 10, "America/New_York"))

    def test_the_time_is_said_the_way_the_site_says_it(self):
        label = edtech_index.snapshot_label
        self.assertEqual(label({}), "4:10p ET")
        self.assertEqual(label({"index_snapshot_time": "16:00"}), "4p ET")
        self.assertEqual(label({"index_snapshot_time": "09:05", "index_snapshot_timezone": "America/Los_Angeles"}), "9:05a PT")
        self.assertEqual(label({"index_snapshot_time": "00:00"}), "12a ET")
        self.assertEqual(label({"index_snapshot_time": "12:30"}), "12:30p ET")


class Due(unittest.TestCase):
    def test_due_from_the_shows_own_time_and_not_before(self):
        show = dict(SHOW, index_snapshot_time="17:30")
        self.assertFalse(due_at(show, 2026, 12, 14, 17, 29))
        self.assertTrue(due_at(show, 2026, 12, 14, 17, 30))

    def test_the_time_is_read_in_the_shows_own_zone(self):
        show = dict(SHOW, index_snapshot_time="16:00", index_snapshot_timezone="America/Los_Angeles")
        self.assertFalse(due_at(show, 2026, 12, 14, 18, 59))
        self.assertTrue(due_at(show, 2026, 12, 14, 19, 0))

    def test_once_a_day_and_never_on_a_weekend(self):
        self.assertFalse(due_at(dict(SHOW, index_last_refresh_date="2026-12-14"), 2026, 12, 14, 20, 0))
        self.assertFalse(due_at(SHOW, 2026, 12, 12, 20, 0))


if __name__ == "__main__":
    unittest.main()
