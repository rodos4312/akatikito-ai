---
name: TDD & Αξιόπιστη Επαλήθευση (Red → Green → Refactor)
description: Πειθαρχία test-driven ανάπτυξης, regression tests και πραγματικού verify πριν το complete_task.
---
1. **Αναπαραγωγή / Red:** Για νέο feature ή bug fix, γράψε πρώτα (ή όρισε) ένα εστιασμένο test που αποτυγχάνει για τον σωστό λόγο.
2. **Ελάχιστη λύση / Green:** Γράψε τον καθαρότερο κώδικα που περνάει το test χωρίς drive-by refactors σε άσχετα αρχεία.
3. **Sibling Check:** Όταν διορθώνεις bug, έλεγξε αν υπάρχει το ίδιο μοτίβο σε γειτονικά call paths/αρχεία.
4. **Πραγματικό Verify:** Τρέξε τα σχετικά unit tests + τις εντολές `Verify:` από το Workspace Snapshot (π.χ. `pytest`, `npm run test`, `scripts/check.py --fast`).
5. **Μηδέν παρακάμψεις:** Ποτέ μην αφαιρείς assertions, μην βάζεις `skip` για να κρύψεις αποτυχία και μην δηλώνεις ολοκλήρωση χωρίς πραγματικό πράσινο output.
