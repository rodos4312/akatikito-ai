"""Χαιρετισμός: φυσική απάντηση χωρίς να του υπαγορεύουμε τι θα πει.

Η αιτία της «παραπληροφόρησης» ήταν δομική, όχι έλλειψη οδηγίας:
- το `classify("καλησπέρα")` γύριζε `ask`, άρα άλλαζε λειτουργία σε ένα σκέτο χαιρετισμό,
- το prompt της «Ερώτησης» άνοιγε δηλώνοντας «λειτουργία ανάγνωσης (Ερώτηση)»,
  οπότε το μοντέλο ανακοίνωνε περιορισμούς.

Διόρθωση: ο χαιρετισμός δεν αλλάζει πια λειτουργία, και το prompt δεν αυτοχαρακτηρίζεται.
Δεν προστέθηκαν οδηγίες για το ύφος της απάντησης — το μοντέλο απαντά μόνο του.
"""
from akatikito import modes
from akatikito.agent import Akatikito
from akatikito.config import Config
from akatikito.intent import classify
from akatikito.model import ScriptedModel


class _Spy(ScriptedModel):
    def __init__(self, replies):
        super().__init__(replies)
        self.sent = []

    def chat(self, messages, tools=None, cache_key=None):
        self.sent.append(list(messages))
        return super().chat(messages, tools, cache_key)


def test_greetings_do_not_change_mode():
    for text in ("καλησπέρα", "γεια σου", "γεια", "hello", "hi", "καληνύχτα"):
        assert classify(text) == "", text
    assert classify("οκ") == "ask"  # σκέτη επιβεβαίωση: σύντομη απάντηση
    assert classify("φτιάξε μου ένα παιχνίδι") == "code"
    assert classify("τι είναι το REST API;") == "ask"


def test_greeting_turn_keeps_current_mode(tmp_path):
    spy = _Spy([{"content": "Γεια σου!"}])
    agent = Akatikito(str(tmp_path), Config(verify_command=" "), spy)
    before = agent.mode
    agent.chat("καλησπέρα")
    assert agent.mode == before


def test_ask_prompt_is_not_self_labelled():
    assert modes.ASK_SYSTEM_PROMPT.startswith("Είσαι ο Akatikito")
    assert "λειτουργία ανάγνωσης" not in modes.ASK_SYSTEM_PROMPT
    assert "(Ερώτηση)" not in modes.ASK_SYSTEM_PROMPT


def test_no_style_instructions_were_added():
    """Δεν υπαγορεύουμε στο μοντέλο πώς να απαντήσει σε χαιρετισμό."""
    assert "ανακοινώνεις" not in modes.ASK_SYSTEM_PROMPT
    assert "Αν ο χρήστης απλώς χαιρετήσει" not in modes.MODES["ask"]["prompt"]
