---
name: Χάρτης Υποσυστημάτων Akatikito (Feature Map)
description: Επαληθευμένος χάρτης λειτουργιών, αρχείων, διαγνωστικών και κανόνων του ίδιου του Akatikito — φόρτωσέ το πριν απαντήσεις για δυνατότητες του Akatikito ή πριν τον τροποποιήσεις/διαγνώσεις.
---
# Χάρτης Υποσυστημάτων Akatikito (Feature Map)

Χρησιμοποίησε αυτόν τον οδηγό όταν απαντάς πώς λειτουργεί ο Akatikito, όταν επιλέγεις ποιο υποσύστημα να χρησιμοποιήσεις ή πριν προτείνεις/εφαρμόσεις αλλαγές στον ίδιο τον Akatikito.

## Πότε να το φορτώνεις
- Πριν δηλώσεις ότι μια δυνατότητα του Akatikito υπάρχει, λείπει, έχει bug ή χρειάζεται αντικατάσταση.
- Πριν ρυθμίσεις, επεκτείνεις ή διαγνώσεις τον ίδιο τον Akatikito.
- Όταν διαλέγεις ανάμεσα σε μνήμη, Code Engine, APK builder, Live Preview, Mobile bridge, MCP ή Doctor.

## Κανόνας 4 Επιπέδων Αλήθειας (ΑΥΣΤΗΡΑ)
Ξεχώριζε πάντα στις απαντήσεις σου:
1. **Υπάρχει στον κώδικα:** ο κώδικας υπάρχει στο repo (`read_file` / `search_project`).
2. **Είναι εγκατεστημένο:** τρέχει στην ενεργή εγκατάσταση/έκδοση.
3. **Είναι ρυθμισμένο/διαθέσιμο:** υπάρχουν API keys, εργαλεία (π.χ. JDK/Android SDK, Node, MCP) και άδειες.
4. **Επαληθεύτηκε:** πέρασε πραγματικός έλεγχος/test σε αυτή την έκδοση.

> Μια προαιρετική ενσωμάτωση που δεν έχει ρυθμιστεί (π.χ. MCP server ή Android SDK σε PC χωρίς Android) **ΔΕΝ** είναι σπασμένη εγκατάσταση.

## Πίνακας Υποσυστημάτων (Σχετικές διαδρομές από το root)

| Υποσύστημα | Ρόλος & σωστή χρήση | Κύρια αρχεία αναφοράς |
| --- | --- | --- |
| Πυρήνας Agent & Prompt | Turn loop, slim prompt, frozen workspace snapshot, routing | `akatikito/agent.py`, `akatikito/agent_loop.py`, `akatikito/agent_prompts.py`, `akatikito/workspace_snapshot.py` |
| Slim Core & `tool_search` | 27 core εργαλεία στο `code` mode + on-demand ξεκλείδωμα deferred tools | `akatikito/tool_search.py`, `akatikito/modes.py`, `akatikito/tools.py` |
| Code Engine & Reviewer | Classic vs Advanced (έως 3 παράλληλοι workers + Independent Reviewer) | `akatikito/code_engine_orchestrator.py`, `akatikito/subtasks.py`, `akatikito/editing.py` |
| Διαδραστική Ροή Chat | Clarify Card (A/B/C/D), `/btw` side questions, Queue/Steer, Live Preview | `akatikito/clarify.py`, `akatikito/side_question.py`, `akatikito/message_queue.py`, `akatikito/preview_server.py` |
| Multi-Session Server & UI | Απομόνωση καρτελών, per-session locks/approvals, 20 UI JS modules | `akatikito/app_api_server.py`, `akatikito/session_runner.py`, `akatikito/ui.html`, `akatikito/ui/session_tabs.js` |
| Android APK Builder | 5s Zero-Gradle signed APK (WebView, Native Java & Flutter) | `akatikito/apk_builder.py`, `akatikito/toolchain_env.py`, `skills/android-apk-builder.md` |
| Μνήμη, Skills & Ασφάλεια | SQLite μνήμη, Skills Guard, bare-git checkpoints, hash-chained audit | `akatikito/memory_store.py`, `akatikito/skills.py`, `akatikito/skills_guard.py`, `akatikito/checkpoints.py`, `akatikito/audit_log.py` |
| Web, Browser & MCP | Single-flight TTL web cache, Chromium SPA fetch, MCP servers/OAuth | `akatikito/network_tools.py`, `akatikito/web_cache.py`, `akatikito/browser_web.py`, `akatikito/mcp_client.py` |
| Mobile Bridge & Sync | Σύνδεση κινητού & συγχρονισμός shared core με Mobile repo | `akatikito/mobile_bridge.py`, `scripts/sync_shared_core.py` |
| Διάγνωση, Audits & Docs | 26 έλεγχοι Doctor, Subsystem Audit, MEU Radar, 9 quality gates | `akatikito/doctor.py`, `scripts/subsystem_audit.py`, `scripts/meu_benchmark_radar.py`, `scripts/check.py`, `docs/ARCHITECTURE.md`, `docs/SETTINGS.md` |

## Διαδικασία Λειτουργίας & Συντήρησης
1. **Διάγνωση πριν την αλλαγή:** Για προβλήματα του Akatikito τρέξε πρώτα read-only έλεγχο (`python -m akatikito.doctor --json`, `python scripts/subsystem_audit.py` ή `python scripts/check.py --fast`) πριν προτείνεις επισκευή.
2. **Μην ξαναφτιάχνεις υπάρχον υποσύστημα:** Πριν γράψεις νέο module, έλεγξε τον παραπάνω πίνακα και το `docs/ARCHITECTURE.md` — επέκτεινε το υπάρχον υποσύστημα.
3. **Κανόνες ποιότητας (απαράβατοι):**
   - Όλα τα αρχεία `<= 800` γραμμές · Python & JS Cyclomatic Complexity `<= 20`.
   - Μηδέν `innerHTML` σε νέα UI JS · κάθε νέο `akatikito/ui/<name>.js` δηλώνεται **και** στο `akatikito/ui.html` **και** στο `UI_ASSETS` του `akatikito/app_api_server.py`.
   - Κάθε νέο πεδίο στο `Settings` (`akatikito/settings.py`) τεκμηριώνεται στο `docs/SETTINGS.md`.
   - Ποτέ `--no-verify` · ποτέ αφαίρεση tests/assertions.
4. **Επαλήθευση:** Κλείσε με πραγματικά στοιχεία: ποια εντολή έτρεξε, τι πέρασε και τι μένει εκκρεμές.
