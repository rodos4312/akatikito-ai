"""Η έξοδος ελέγχου συμπτύσσεται: μένουν οι αποτυχίες, η πλήρης έξοδος αρχειοθετείται."""
import tempfile
import unittest
from pathlib import Path

from akatikito.failure_digest import DIGEST_AT, digest
from akatikito.workspace import Workspace


def _ws():
    return Workspace(Path(tempfile.mkdtemp()))


class FailureDigestTest(unittest.TestCase):
    def setUp(self):
        self.ws = _ws()

    def test_long_failure_output_is_digested(self):
        noise = "PASS tests/a.py::t1\n" * 400
        tail = ("FAILED tests/a.py::test_balance - AssertionError: 1 != 2\n"
                "E   assert 1 == 2\n"
                "=== 1 failed, 399 passed in 3.1s ===")
        out = digest(self.ws, noise + tail)
        self.assertLess(len(out), 3000)
        self.assertIn("test_balance", out)
        self.assertIn("ΑΠΟΤΥΧΙΕΣ", out)
        self.assertIn("1 failed, 399 passed", out)
        self.assertIn("recall_context id=", out)

    def test_short_output_is_untouched(self):
        text = "returncode=0\n146 passed in 1.2s"
        self.assertEqual(digest(self.ws, text), text)

    def test_long_non_test_output_is_untouched(self):
        text = "κάτι άλλο\n" * 5000
        self.assertEqual(digest(self.ws, text), text)

    def test_threshold_is_respected(self):
        text = "PASS\n" * 10
        self.assertLess(len(text), DIGEST_AT)
        self.assertEqual(digest(self.ws, text), text)


if __name__ == "__main__":
    unittest.main()
