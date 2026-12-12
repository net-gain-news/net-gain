import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import captivate_client as cc

PAGE = "https://netgain.news/edtech/a-story/"
EPISODE = {
    "id": "ep-1", "title": "T", "itunes_title": "", "media_id": "media-1", "published_date": "2026/12/11 13:50:00",
    "status": "Published", "shownotes": "<p>n</p>", "summary": "", "itunes_subtitle": "", "episode_art": "art.jpg",
    "explicit": "clean", "episode_type": "full", "episode_number": 56, "itunes_block": "false", "link": None,
}


class FakeCaptivate:
    def __init__(self, link=None, store_link=True):
        self.episode = dict(EPISODE, link=link)
        self.store_link, self.puts = store_link, []

    def ensure_authenticated(self):
        pass

    def get_episode(self, episode_id):
        return {"episode": dict(self.episode)}

    def update_episode(self, episode_id, payload):
        self.puts.append(payload)
        if self.store_link and "link" in payload:
            self.episode["link"] = payload["link"]

    def get_media_slots(self, media_id):
        return list(self.slots)

    slots = [{"type": "post", "slot_type": "dynamic", "total_ad_slots": 1, "subSlots": [{"media_name": "Old sponsor ad"}]}]


class Payload(unittest.TestCase):
    def test_an_existing_link_is_resent_so_no_update_clears_it(self):
        self.assertEqual(cc.episode_update_payload(dict(EPISODE, link=PAGE), "show", "media")["link"], PAGE)

    def test_no_link_is_invented_for_an_episode_without_one(self):
        self.assertNotIn("link", cc.episode_update_payload(EPISODE, "show", "media"))


class SetLink(unittest.TestCase):
    def test_sets_the_address_and_resends_every_other_field(self):
        cap = FakeCaptivate()
        self.assertEqual(cc.set_episode_link(cap, "show", "ep-1", PAGE), "set")
        self.assertEqual(cap.puts[0]["link"], PAGE)
        for key in ("title", "media_id", "status", "episode_number", "episode_art"):
            self.assertEqual(cap.puts[0][key], EPISODE[key])

    def test_does_nothing_when_the_address_is_already_right(self):
        cap = FakeCaptivate(link=PAGE)
        self.assertEqual(cc.set_episode_link(cap, "show", "ep-1", PAGE), "already set")
        self.assertEqual(cap.puts, [])

    def test_raises_when_captivate_does_not_keep_the_address(self):
        with self.assertRaises(cc.CaptivateError):
            cc.set_episode_link(FakeCaptivate(store_link=False), "show", "ep-1", PAGE)

    def test_raises_when_something_else_moved(self):
        cap = FakeCaptivate()
        original = cap.update_episode

        def drifting(episode_id, payload):
            original(episode_id, payload)
            cap.episode["status"] = "Draft"
        cap.update_episode = drifting
        with self.assertRaises(cc.CaptivateError):
            cc.set_episode_link(cap, "show", "ep-1", PAGE)

    def test_an_older_episodes_hand_set_ad_slots_are_left_alone_and_not_a_problem(self):
        self.assertEqual(cc.set_episode_link(FakeCaptivate(), "show", "ep-1", PAGE), "set")

    def test_raises_when_the_update_changed_the_ad_slots(self):
        cap = FakeCaptivate()
        original = cap.update_episode

        def clobbering(episode_id, payload):
            original(episode_id, payload)
            cap.slots = []
        cap.update_episode = clobbering
        with self.assertRaises(cc.CaptivateError):
            cc.set_episode_link(cap, "show", "ep-1", PAGE)


if __name__ == "__main__":
    unittest.main()
