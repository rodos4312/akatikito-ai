"""write_file με πολλά αρχεία σε μία κλήση: λιγότεροι γύροι, ίδια ασφάλεια.

Το πρόβλημα που λύνει: για 9 αρχεία ο agent έκανε 9 ξεχωριστές κλήσεις, δηλαδή
9 ολόκληρα γύροι μοντέλου (κάθε γύρος ξαναστέλνει όλο το context).
"""
import tempfile
import unittest
from pathlib import Path

from akatikito import tools
from akatikito.workspace import Workspace


class WriteBatchTest(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp())
        self.ws = Workspace(self.project)

    def test_many_files_in_one_call(self):
        out = tools.write_file(self.ws, files=[
            {"path": "game/index.html", "content": "<h1>x</h1>"},
            {"path": "game/app.js", "content": "console.log(1)"},
            {"path": "game/style.css", "content": "body{}"},
        ])
        self.assertIn("γράφτηκαν 3 αρχεία", str(out))
        for name in ("index.html", "app.js", "style.css"):
            self.assertTrue((self.project / "game" / name).is_file(), name)

    def test_all_or_nothing_when_one_exists(self):
        (self.project / "game").mkdir()
        (self.project / "game" / "index.html").write_text("old", encoding="utf-8")
        out = tools.write_file(self.ws, files=[
            {"path": "game/new.js", "content": "1"},
            {"path": "game/index.html", "content": "2"},
        ])
        self.assertTrue(str(out).startswith("ΣΦΑΛΜΑ"))
        self.assertFalse((self.project / "game" / "new.js").exists(), "δεν γράφεται τίποτα")
        self.assertEqual((self.project / "game" / "index.html").read_text(encoding="utf-8"), "old")

    def test_syntax_error_writes_nothing(self):
        out = tools.write_file(self.ws, files=[
            {"path": "ok.py", "content": "print(1)"},
            {"path": "bad.py", "content": "def broken(:"},
        ])
        self.assertTrue(str(out).startswith("ΣΦΑΛΜΑ"))
        self.assertFalse((self.project / "ok.py").exists())

    def test_path_and_files_are_exclusive(self):
        out = tools.write_file(self.ws, path="a.txt", content="x",
                               files=[{"path": "b.txt", "content": "y"}])
        self.assertTrue(str(out).startswith("ΣΦΑΛΜΑ"))
        self.assertFalse((self.project / "a.txt").exists())

    def test_missing_fields_rejected(self):
        out = tools.write_file(self.ws, files=[{"path": "a.txt"}])
        self.assertTrue(str(out).startswith("ΣΦΑΛΜΑ"))
        out = tools.write_file(self.ws, files=[{"content": "x"}])
        self.assertTrue(str(out).startswith("ΣΦΑΛΜΑ"))

    def test_too_many_files(self):
        out = tools.write_file(self.ws, files=[{"path": f"f{i}.txt", "content": "x"} for i in range(21)])
        self.assertIn("έως 20", str(out))

    def test_loose_root_is_still_denied(self):
        hub = Path(tempfile.mkdtemp())
        (hub / "courier").mkdir()
        (hub / "paroxos").mkdir()
        ws = Workspace(hub)
        out = tools.write_file(ws, files=[{"path": "loose.html", "content": "x"}])
        self.assertIn("ΑΠΟΡΡΙΨΗ", str(out))
        self.assertFalse((hub / "loose.html").exists())

    def test_validation_rejects_both_forms(self):
        self.assertIsNotNone(tools.validate_arguments("write_file", {"path": "a", "files": []}))
        self.assertIsNone(tools.validate_arguments("write_file", {"path": "a", "content": "x"}))


if __name__ == "__main__":
    unittest.main()
