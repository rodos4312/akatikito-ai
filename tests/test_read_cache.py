"""Μεγάλες αναγνώσεις κόβονται: το context πληρώνεται σε κάθε επόμενο γύρο.

Σημείωση: υπάρχει ήδη φρουρός για επαναλαμβανόμενες αναγνώσεις (test_source_understanding),
γι' αυτό δεν προστέθηκε δεύτερος μηχανισμός — μόνο το όριο στο «wide read».
"""
import tempfile
import unittest
from pathlib import Path

from akatikito import tools
from akatikito.workspace import Workspace


class WideReadCapTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.ws = Workspace(self.root)

    def test_wide_read_is_capped(self):
        big = self.root / "huge.css"
        big.write_text(chr(10).join(f".c{n} {{ color: #00{n%10}{n%10}00; }}" for n in range(6000)), encoding="utf-8")
        out = tools.read_file(self.ws, "huge.css", full=True)
        # Όριο όσο υπόσχεται το εργαλείο (~80k): τα κομμάτια καταλήγουν έτσι κι αλλιώς στο ιστορικό, απλώς με
        # περισσότερες κλήσεις (δοκιμή 2026-12-01). Κόβεται καθαρά σε γραμμή με συνέχεια — όχι τρύπα στη μέση.
        self.assertLessEqual(len(out), tools.WIDE_READ_CHARS + 400)
        self.assertIn("Συνέχεια με read_file", out)
        self.assertIn(".c0 ", out)

    def test_ranged_read_still_returns_content(self):
        self.root.joinpath("core.js").write_text(chr(10).join(f"const v{n} = {n};" for n in range(400)), encoding="utf-8")
        out = tools.read_file(self.ws, "core.js", start=100, end=150)
        self.assertIn("const v100", out)


if __name__ == "__main__":
    unittest.main()
