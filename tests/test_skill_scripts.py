"""Scripts μέσα σε συνταγή: ασφαλής εντοπισμός και εκτέλεση μόνο από την κανονική διαδρομή."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from akatikito import skill_scripts


class SkillScriptsTest(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp())
        self.folder = skill_scripts.scripts_dir(self.project, "kantina-setup")
        self.folder.mkdir(parents=True)
        (self.folder / "check.py").write_text("print('ok')", encoding="utf-8")
        (self.folder / "notes.txt").write_text("x", encoding="utf-8")

    def test_list_only_runnable(self):
        self.assertEqual(skill_scripts.list_scripts(self.project, "kantina-setup"), ["check.py"])

    def test_bad_skill_name(self):
        self.assertEqual(skill_scripts.list_scripts(self.project, "../etc"), [])
        with self.assertRaises(ValueError):
            skill_scripts.scripts_dir(self.project, "../etc")

    def test_traversal_and_suffix_rejected(self):
        with self.assertRaises(ValueError):
            skill_scripts.resolve(self.project, "kantina-setup", "../check.py")
        with self.assertRaises(ValueError):
            skill_scripts.resolve(self.project, "kantina-setup", "notes.txt")
        with self.assertRaises(ValueError):
            skill_scripts.resolve(self.project, "kantina-setup", "missing.py")

    def test_command_uses_python_and_quotes(self):
        command = skill_scripts.command_for(self.project, "kantina-setup", "check.py", "--fast")
        self.assertIn("check.py", command)
        self.assertTrue(command.endswith("--fast"))
        self.assertIn('"', command)

    def test_args_are_one_line(self):
        with self.assertRaises(ValueError):
            skill_scripts.command_for(self.project, "kantina-setup", "check.py", "a\nb")

    def test_handler_goes_through_run_command(self):
        from akatikito import features

        ws = type("W", (), {"root": self.project})()
        with mock.patch("akatikito.tools.run_command", return_value="returncode=0\nok") as spy:
            out = features.run_skill_script(ws, "kantina-setup", "check.py", "--fast")
        self.assertEqual(out, "returncode=0\nok")
        self.assertTrue(spy.called, "η εκτέλεση πρέπει να περνά από run_command")
        sent = spy.call_args[0][1]
        self.assertIn("check.py", sent)

    def test_handler_reports_clean_error(self):
        from akatikito import features

        ws = type("W", (), {"root": self.project})()
        out = features.run_skill_script(ws, "kantina-setup", "../x.py")
        self.assertTrue(out.startswith("ΣΦΑΛΜΑ:"))

    def test_save_script_copies(self):
        source = self.project / "tool.py"
        source.write_text("print(1)", encoding="utf-8")
        target = skill_scripts.save_script(self.project, "kantina-setup", source)
        self.assertTrue(target.is_file())
        self.assertEqual(target.parent, self.folder)
        self.assertTrue(source.is_file(), "το αρχικό δεν σβήνεται")


if __name__ == "__main__":
    unittest.main()
