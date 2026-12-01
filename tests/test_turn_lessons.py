"""Η γνώση του γύρου γίνεται συνταγή και δεν χάνεται.

Ελέγχει δύο πράγματα:
1. `build_lesson` κρατά μόνο ό,τι έχει απόδειξη επιτυχίας (αρχείο + εντολή με returncode=0).
2. `capture` τη γράφει ως skill του project, και δεν διπλογράφει αν υπάρχει.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from akatikito import turn_lessons


def _call(name, args):
    return {"function": {"name": name, "arguments": json.dumps(args)}}


def _turn(files=(), commands=(), result="returncode=0\n2 passed"):
    rows = [{"role": "user", "content": "φτιάξε το παιχνίδι"}]
    calls = [_call("write_file", {"path": p, "content": "x"}) for p in files]
    if commands:
        calls.append(_call("run_command", {"command": commands[0]}))
    rows.append({"role": "assistant", "content": "", "tool_calls": calls})
    rows.append({"role": "tool", "name": "write_file", "content": "ΕΓΙΝΕ"})
    if commands:
        rows.append({"role": "tool", "name": "run_command", "content": result})
    return rows


class LessonTest(unittest.TestCase):
    def test_lesson_needs_files_and_success(self):
        self.assertIsNone(turn_lessons.build_lesson(_turn()))
        self.assertIsNone(turn_lessons.build_lesson(_turn(files=["kantina/index.html"])))
        lesson = turn_lessons.build_lesson(_turn(files=["kantina/index.html"], commands=["node x.js"]))
        self.assertIsNotNone(lesson)

    def test_failed_command_is_not_a_lesson(self):
        rows = _turn(files=["kantina/index.html"], commands=["node x.js"], result="returncode=1\nError")
        self.assertIsNone(turn_lessons.build_lesson(rows))

    def test_name_and_steps(self):
        lesson = turn_lessons.build_lesson(
            _turn(files=["kantina/index.html", "kantina/style.css"], commands=["node kantina/test.js"])
        )
        self.assertEqual(lesson["name"], "kantina-setup")
        self.assertEqual(len([s for s in lesson["steps"] if s.startswith("Δημιουργήθηκε")]), 2)
        self.assertTrue(any("node kantina/test.js" in s for s in lesson["steps"]))
        self.assertLessEqual(len(lesson["steps"]), turn_lessons.MAX_STEPS)

    def test_greek_folder_becomes_latin_slug(self):
        lesson = turn_lessons.build_lesson(_turn(files=["καντίνα/index.html"], commands=["echo ok"]))
        self.assertEqual(lesson["name"], "kantina-setup")

    def test_slug_is_safe(self):
        self.assertEqual(turn_lessons._slug("!!!"), "project-recipe")
        self.assertRegex(turn_lessons._slug("Cantina Tycoon / end"), r"^[a-z0-9-]+$")

    def test_capture_writes_project_skill(self):
        project = Path(tempfile.mkdtemp())
        data = Path(tempfile.mkdtemp())
        agent = type("A", (), {"ws": type("W", (), {"root": project})(),
                               "messages": _turn(files=["kantina/index.html"], commands=["echo ok"])})()
        with mock.patch("akatikito.memory.DIR", data):
            first = turn_lessons.capture(agent)
            second = turn_lessons.capture(agent)
        self.assertEqual(first["name"], "kantina-setup")
        target = project / ".akatikito" / "skills" / "kantina-setup.md"
        self.assertTrue(target.is_file())
        body = target.read_text(encoding="utf-8")
        self.assertIn("kantina/index.html", body)
        self.assertIn("echo ok", body)
        self.assertEqual(second["name"], first["name"])

    def test_capture_never_raises(self):
        agent = type("A", (), {"ws": None, "messages": None})()
        self.assertIsNone(turn_lessons.capture(agent))


if __name__ == "__main__":
    unittest.main()
