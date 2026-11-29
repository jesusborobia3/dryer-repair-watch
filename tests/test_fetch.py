import io
import json
import unittest
from unittest import mock

from drw import fetch


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Fetch(unittest.TestCase):
    def test_pages_until_empty_and_sends_referer(self):
        pages = [{"size": 3, "hits": [{"a": 1}, {"a": 2}]}, {"size": 3, "hits": [{"a": 3}]}, {"size": 3, "hits": []}]
        seen = []

        def opener(req, timeout):
            seen.append(req)
            return FakeResp(json.dumps(pages[len(seen) - 1]).encode())

        with mock.patch("time.sleep"):
            size, hits = fetch.fetch_all(opener=opener)
        self.assertEqual((size, len(hits)), (3, 3))
        self.assertEqual(len(seen), 3)
        self.assertIn("tumbledryers20232534", seen[0].get_header("Referer"))
        self.assertIn("_page=2", seen[1].full_url)
