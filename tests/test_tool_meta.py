"""Κλειδώνει τη μία δήλωση για ανάγνωση/ενέργεια/παράλληλη ανάγνωση (`tool_meta`).

Αν κάποιος προσθέσει ή αφαιρέσει εργαλείο από αυτά τα σύνολα, αλλάζει σιωπηλά
συμπεριφορά (τι τρέχει παράλληλα, τι μετράει ως ανάγνωση, τι ζητά έγκριση).
Το test αποτυγχάνει και απαιτεί συνειδητή ενημέρωση του snapshot.
"""
import unittest

from akatikito import tool_meta

EXPECTED_READ = {
    "browser_fetch", "git_status_diff", "github_issues", "github_read", "github_search",
    "list_files", "list_memory", "list_reminders", "list_skills", "read_document",
    "read_file", "search_in_file", "search_past_sessions", "search_project",
    "vision_analyze", "web_fetch", "web_news", "web_search", "youtube_transcript",
}
EXPECTED_ACTION = {
    "add_reminder", "create_excel_sheet", "create_pdf_document",
    "create_word_document", "done_reminder",
}
EXPECTED_DOCUMENT = {
    "convert_data_file", "create_excel_sheet", "create_pdf_document", "create_word_document",
}
EXPECTED_PARALLEL = {
    "browser_fetch", "file_operation_history", "find_references", "find_relevant_files",
    "github_issues", "github_read", "github_search", "lint_check", "list_files",
    "read_file", "read_symbol", "search_documents", "search_in_file", "search_project",
    "smoke_check", "vision_analyze", "web_fetch", "web_news", "web_search", "youtube_transcript",
}


class ToolMetaTest(unittest.TestCase):
    def test_read_tools_snapshot(self):
        self.assertEqual(set(tool_meta.READ_TOOLS), EXPECTED_READ)

    def test_action_tools_snapshot(self):
        self.assertEqual(set(tool_meta.ACTION_TOOLS), EXPECTED_ACTION)

    def test_document_actions_are_actions(self):
        self.assertEqual(set(tool_meta.DOCUMENT_ACTION_TOOLS), EXPECTED_DOCUMENT)
        # Το convert_data_file παράγει έγγραφο αλλά δεν μετράει ως «ενέργεια» στο workflows
        # (μετατροπή, όχι δημιουργία). Το κρατάμε ρητά, αντί να το «διορθώσουμε» σιωπηλά.
        self.assertTrue(
            tool_meta.DOCUMENT_ACTION_TOOLS - {"convert_data_file"} <= tool_meta.ACTION_TOOLS)

    def test_parallel_reads_snapshot(self):
        self.assertEqual(set(tool_meta.PARALLEL_READ_TOOLS), EXPECTED_PARALLEL)

    def test_read_and_action_do_not_overlap(self):
        self.assertEqual(tool_meta.READ_TOOLS & tool_meta.ACTION_TOOLS, frozenset())

    def test_kind_helper(self):
        self.assertEqual(tool_meta.kind("read_file"), "read")
        self.assertEqual(tool_meta.kind("add_reminder"), "action")
        self.assertEqual(tool_meta.kind("write_file"), "other")

    def test_consumers_read_the_same_source(self):
        from akatikito import execution, workflows

        self.assertEqual(execution.PARALLEL_READS, tool_meta.PARALLEL_READ_TOOLS)
        self.assertEqual(workflows.READS, tool_meta.READ_TOOLS)
        self.assertEqual(workflows.ACTIONS, tool_meta.ACTION_TOOLS)
        self.assertEqual(workflows.DOCUMENT_ACTIONS, tool_meta.DOCUMENT_ACTION_TOOLS)

    def test_registry_agrees(self):
        from akatikito import tool_registry

        registry = tool_registry.build()
        self.assertEqual(set(registry.parallel_reads()), set(tool_meta.PARALLEL_READ_TOOLS))
        for name in tool_meta.READ_TOOLS:
            if name in registry.rows:
                self.assertEqual(registry.rows[name].workflow, "read")


if __name__ == "__main__":
    unittest.main()
