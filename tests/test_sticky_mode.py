"""Μια ερώτηση δεν υποβαθμίζει λειτουργία όσο υπάρχει ανοιχτή εργασία.

Σενάριο που το προκάλεσε: ο agent γράφει 11 αρχεία σε λειτουργία Code, ο χρήστης
ρωτά «γιατί τόσα βήματα; πού κόλλησες;», η ερώτηση ταξινομείται ως `ask`, η
λειτουργία γίνεται read-only και η δουλειά σταματά ζητώντας άδεια για να συνεχίσει.
"""
from akatikito.agent import Akatikito, _inconclusive_check
from akatikito.config import Config
from akatikito.model import ScriptedModel


def _agent(tmp_path, replies):
    return Akatikito(str(tmp_path), Config(verify_command=" "), ScriptedModel(replies))


def test_question_does_not_downgrade_while_task_is_open(tmp_path):
    ag = _agent(tmp_path, [
        {"content": "Ξεκινάω το παιχνίδι."},
        {"content": "Επειδή έτρεξα πολλούς ελέγχους."},
    ])
    ag.chat("Φτιάξε μου ένα παιχνίδι courier.")
    assert ag.mode == "code"
    assert ag.task.status in ("active", "blocked")

    ag.chat("Γιατί τόσα βήματα; Πού κόλλησες;")

    assert ag.mode == "code", "η ερώτηση κράτησε τη λειτουργία εργασίας"


def test_question_downgrades_when_nothing_is_open(tmp_path):
    ag = _agent(tmp_path, [{"content": "Σύντομη απάντηση."}])
    ag.chat("Τι είναι το REST API;")
    assert ag.mode == "ask"


def test_inconclusive_check_separates_encoding_failures():
    # findstr με ελληνικά: exit 1, καθόλου έξοδος -> ασαφές, όχι αποτυχία
    assert _inconclusive_check("returncode=1") is True
    assert _inconclusive_check("returncode=1\n(καμία έξοδος)") is True
    # πραγματική αποτυχία με περιεχόμενο
    assert _inconclusive_check("returncode=1\n146 passed") is False
    assert _inconclusive_check("returncode=1\nFAILED tests/sim.test.js") is False
    # καθαρή επιτυχία δεν είναι ασάφεια
    assert _inconclusive_check("returncode=0") is False
