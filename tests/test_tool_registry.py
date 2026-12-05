"""Έλεγχοι για τον ενιαίο πίνακα εργαλείων (`akatikito.tool_registry`).

Ο πίνακας δεν αλλάζει συμπεριφορά· κλειδώνει ότι spec, εκτελεστής και modes
παραμένουν ενωμένα. Αν κάποιος προσθέσει spec χωρίς εκτελεστή (ή αφαιρέσει
handler χωρίς να σβήσει το spec), αυτό το αρχείο αποτυγχάνει.
"""
import unittest
from unittest import mock

from akatikito import tool_registry as reg


class ToolRegistryTest(unittest.TestCase):
    def setUp(self):
        self.registry = reg.build()

    def test_no_gaps(self):
        self.assertEqual(self.registry.gaps(), [])
        self.assertTrue(self.registry.rows, "ο πίνακας δεν πρέπει να είναι κενός")

    def test_counts_are_stable(self):
        summary = reg.summary(self.registry)
        self.assertEqual(summary["tools"], 79)
        self.assertEqual(summary["handlers"], 71)
        self.assertEqual(summary["special"], 8)
        self.assertEqual(summary["tools"], summary["handlers"] + summary["special"])

    def test_every_row_has_spec_and_executor(self):
        for name, row in self.registry.rows.items():
            with self.subTest(name=name):
                self.assertEqual(((row.spec or {}).get("function") or {}).get("name"), name)
                self.assertIn(row.executor, {reg.EXECUTOR_HANDLER, reg.EXECUTOR_SPECIAL})
                self.assertEqual(row.spec.get("type"), "function")

    def test_skill_script_tool_is_offered_where_commands_are(self):
        row = self.registry.rows["run_skill_script"]
        self.assertEqual(row.exposure, "model")
        self.assertTrue({"code", "debug"} <= set(row.modes))
        self.assertNotIn("run_skill_script", self.registry.rows["read_file"].modes)

    def test_model_tools_are_offered_by_a_mode(self):
        for name in self.registry.model_tools():
            with self.subTest(name=name):
                self.assertTrue(self.registry.rows[name].modes)

    def test_optional_tools_are_reported_not_lost(self):
        not_offered = self.registry.not_offered()
        self.assertTrue(not_offered, "υπάρχουν εργαλεία εκτός μοντέλου· πρέπει να αναφέρονται")
        self.assertNotIn("read_file", sum(not_offered.values(), []))
        self.assertNotIn("edit_file", sum(not_offered.values(), []))

    def test_spec_without_executor_is_caught(self):
        fake = {"type": "function", "function": {"name": "ghost_tool", "description": "", "parameters": {}}}
        with mock.patch.object(reg, "_specs", return_value=list(reg._specs()) + [fake]):
            broken = reg.build()
        self.assertIn("εργαλείο χωρίς εκτελεστή: ghost_tool", broken.gaps())

    def test_orphan_handler_is_caught(self):
        with mock.patch.object(reg, "_handlers", return_value={**reg._handlers(), "orphan_tool": lambda *a, **k: ""}):
            broken = reg.build()
        self.assertIn("handler χωρίς spec: orphan_tool", broken.gaps())

    def test_cli_reports_success(self):
        self.assertEqual(reg.main(["--gaps"]), 0)


if __name__ == "__main__":
    unittest.main()
