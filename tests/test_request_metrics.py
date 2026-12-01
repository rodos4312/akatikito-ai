"""Ο μετρητής χωρίζει το αίτημα σε system / history / tools."""
import json
import tempfile
import unittest
from pathlib import Path

from akatikito.request_metrics import measure, record


class RequestMetricsTest(unittest.TestCase):
    def test_splits_system_history_tools(self):
        msgs = [
            {"role": "system", "content": "x" * 4000},
            {"role": "user", "content": "y" * 800},
            {"role": "tool", "content": "z" * 2000},
        ]
        tools = [{"type": "function", "function": {"name": "t", "parameters": {}}}]
        data = measure(msgs, tools)
        self.assertGreater(data["system_chars"], 4000)
        self.assertGreater(data["history_chars"], 2800)
        self.assertLess(data["tools_chars"], 200)
        self.assertEqual(data["total_chars"], data["system_chars"] + data["history_chars"] + data["tools_chars"])

    def test_writes_one_json_line(self):
        path = Path(tempfile.mkdtemp()) / "req.log"
        record([{"role": "system", "content": "a"}], None, path)
        record([{"role": "user", "content": "b"}], None, path)
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("est_tokens", json.loads(lines[0]))

    def test_never_raises_on_bad_path(self):
        data = record([{"role": "user", "content": "b"}], None, Path("Z:/δεν/υπάρχει/x.log"))
        self.assertIn("est_tokens", data)


if __name__ == "__main__":
    unittest.main()
