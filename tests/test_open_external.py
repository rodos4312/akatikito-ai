"""Το «άνοιγμα σελίδας» ανοίγει τον πραγματικό browser με URL του τοπικού server."""
import unittest
from unittest import mock

from akatikito.app_api_extras import ExtrasStateMixin


class _Stub(ExtrasStateMixin):
    def __init__(self):
        self.server_url = "http://127.0.0.1:8765"


class OpenExternalPageTest(unittest.TestCase):
    def test_html_page_opens_preview_url(self):
        stub = _Stub()
        with mock.patch("webbrowser.open", return_value=True) as opened:
            result = stub.open_external_page({"path": "dada/index.html"})
        self.assertTrue(result.get("ok"))
        self.assertIn("/preview/dada/index.html", result["url"])
        self.assertEqual(opened.call_count, 1)

    def test_traversal_and_non_html_are_rejected(self):
        stub = _Stub()
        self.assertIn("error", stub.open_external_page({"path": "../secret.html"}))
        self.assertIn("error", stub.open_external_page({"path": "dada/app.js"}))
        self.assertIn("error", stub.open_external_page({}))

    def test_backslashes_are_normalized(self):
        stub = _Stub()
        with mock.patch("webbrowser.open", return_value=True):
            result = stub.open_external_page({"path": "dada\\index.html"})
        self.assertTrue(result.get("ok"))
        self.assertIn("dada/index.html", result["url"])


if __name__ == "__main__":
    unittest.main()
