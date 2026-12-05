"""Μία δήλωση για ό,τι ίσχυε σε δύο-τρία σημεία: ανάγνωση, ενέργεια, παράλληλη ανάγνωση.

Πριν, το ίδιο γεγονός δηλωνόταν χωριστά:
- `execution.PARALLEL_READS` (ποια εργαλεία τρέχουν παράλληλα),
- `workflows.READS` και `workflows.ACTIONS` (τι μετράει ως ανάγνωση ή ως ενέργεια),
- `workflows.DOCUMENT_ACTIONS` (ποια παράγουν έγγραφο).

Τώρα δηλώνονται **εδώ** και οι τρεις καταναλωτές διαβάζουν από εδώ. Το
`akatikito/tool_registry.py` χρησιμοποιεί τα ίδια σύνολα για τον ενιαίο πίνακα,
και το `tests/test_tool_meta.py` κλειδώνει το περιεχόμενο ώστε μια σιωπηλή αλλαγή
συμπεριφοράς να μη περνά.

Κανόνας: νέο εργαλείο → προστίθεται εδώ **μόνο** αν όντως διαβάζει, ενεργεί ή
τρέχει παράλληλα. Τα υπόλοιπα τα κρατά ο πίνακας του `tool_registry`.
"""
from __future__ import annotations

# Εργαλεία που διαβάζουν δεδομένα χωρίς να αλλάζουν κατάσταση.
READ_TOOLS = frozenset({
    "browser_fetch", "git_status_diff", "github_issues", "github_read", "github_search",
    "list_files", "list_memory", "list_reminders", "list_skills", "read_document",
    "read_file", "search_in_file", "search_past_sessions", "search_project",
    "vision_analyze", "web_fetch", "web_news", "web_search", "youtube_transcript",
})

# Εργαλεία που αλλάζουν κατάσταση με ρητή, μικρή ενέργεια (όχι κώδικας).
ACTION_TOOLS = frozenset({
    "add_reminder", "create_excel_sheet", "create_pdf_document",
    "create_word_document", "done_reminder",
})

# Υποσύνολο των ACTIONS που παράγει έγγραφο σε αρχείο.
DOCUMENT_ACTION_TOOLS = frozenset({
    "convert_data_file", "create_excel_sheet", "create_pdf_document", "create_word_document",
})

# Εργαλεία που επιτρέπεται να τρέξουν ταυτόχρονα (μόνο ανάγνωση, χωρίς παρενέργειες).
PARALLEL_READ_TOOLS = frozenset({
    "browser_fetch", "file_operation_history", "find_references", "find_relevant_files",
    "github_issues", "github_read", "github_search", "lint_check", "list_files",
    "read_file", "read_symbol", "search_documents", "search_in_file", "search_project",
    "smoke_check", "vision_analyze", "web_fetch", "web_news", "web_search", "youtube_transcript",
})


def kind(name: str) -> str:
    """'read' | 'action' | 'other' — για τον πίνακα του tool_registry."""
    if name in READ_TOOLS:
        return "read"
    if name in ACTION_TOOLS:
        return "action"
    return "other"
