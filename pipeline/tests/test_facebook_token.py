import os
import stat
import sys
import tempfile
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import facebook_token
import facebook_tools


class Reply:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


def fake_graph(pages):
    def get(url, params=None, **kwargs):
        if url.endswith("oauth/access_token"):
            return Reply({"access_token": "LONG", "expires_in": 5184000})
        if url.endswith("me/accounts"):
            return Reply({"data": pages})
        return Reply({"data": {"expires_at": 0, "scopes": ["pages_manage_posts"]}})

    return get


class FacebookTokenTest(unittest.TestCase):
    def test_connect_keeps_only_page_tokens(self):
        pages = [{"id": "1", "name": "Net Gain Edtech", "access_token": "PAGE", "tasks": ["CREATE_CONTENT"]}]
        with mock.patch.object(facebook_token.requests, "get", side_effect=fake_graph(pages)):
            record = facebook_token.connect("APP", "SECRET", "SHORT", now=100)
        self.assertEqual(record["pages"]["1"]["access_token"], "PAGE")
        self.assertEqual(record["pages"]["1"]["expires_at"], 0)
        for never_kept in ("SECRET", "SHORT", "LONG"):
            self.assertNotIn(never_kept, repr(record))
        self.assertIn("token expires: never", facebook_tools.describe(record))
        self.assertNotIn("WARNING", facebook_tools.describe(record))

    def test_no_pages_is_an_error(self):
        with mock.patch.object(facebook_token.requests, "get", side_effect=fake_graph([])):
            with self.assertRaises(facebook_token.FacebookAuthError):
                facebook_token.connect("APP", "SECRET", "SHORT")

    def test_errors_never_carry_the_address(self):
        failure = requests.ConnectionError("https://graph.facebook.com/x?client_secret=SECRET")
        with mock.patch.object(facebook_token.requests, "get", side_effect=failure):
            with self.assertRaises(facebook_token.FacebookAuthError) as caught:
                facebook_token.connect("APP", "SECRET", "SHORT")
        self.assertNotIn("SECRET", str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)

    def test_a_refusal_reports_facebooks_message(self):
        refusal = Reply({"error": {"code": 190, "message": "Session has expired"}}, 400)
        with mock.patch.object(facebook_token.requests, "get", return_value=refusal):
            with self.assertRaisesRegex(facebook_token.FacebookAuthError, "code 190.*Session has expired"):
                facebook_token.connect("APP", "SECRET", "SHORT")

    def test_saved_file_is_private_and_reads_back(self):
        record = {"app_id": "APP", "obtained_at": 1, "pages": {"1": {"access_token": "PAGE"}}}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "state", "facebook-token.json")
            facebook_token.save_token(record, path)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(facebook_token.load_token(path), record)
            self.assertIsNone(facebook_token.load_token(path + ".missing"))


if __name__ == "__main__":
    unittest.main()
