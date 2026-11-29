# Akatikito — Σχέδιο Αρχιτεκτονικής & Χάρτης Συντήρησης

Οδηγός αναφοράς για το πώς είναι δομημένος ο **Akatikito** (v2.6.x), τι κάνει κάθε υποσύστημα και ποιοι κανόνες ποιότητας προστατεύουν το codebase.

---

## 1. Υψηλού Επιπέδου Ροή Δεδομένων

```mermaid
flowchart LR
    UI["Desktop UI (ui.html + 20 JS / 4 CSS)"] -->|HTTP / SSE| API["app_api_server.py & app_api.py"]
    API -->|/api/btw| BTW["side_question.py (detached one-shot)"]
    API -->|/preview/*| PREV["preview_server.py (jailed static)"]
    API --> RUN["session_runner.py (per-session isolation)"]
    RUN --> Q["message_queue.py · approvals.py · clarify.py"]
    RUN --> AGENT["agent.py · agent_loop.py"]
    AGENT --> ROUTE["agent_routing.py · code_engine_orchestrator.py"]
    AGENT --> TS["tool_search.py (Slim Core + on-demand unlock)"]
    AGENT --> GUARD["tool_guardrails.py · compaction.py"]
    AGENT --> LLM["model.py · model_retry.py · streaming.py"]
    AGENT --> TOOLS["tools.py · editing.py · bg_processes.py"]
    TOOLS --> EXT["network_tools.py + web_cache.py · apk_builder.py · tool_plugins.py · mcp_*"]
    AGENT --> MEM["memory_store.py (SQLite) · skills.py · checkpoints.py"]
```

---

## 2. Πυρήνας Agent, Ταχύτητα & Δρομολόγηση

| Αρχείο | Ρόλος |
| --- | --- |
| `akatikito/agent.py` | Κύρια κλάση `Agent`, session state, διαχείριση ιστορικού, streaming callbacks & lifecycle. |
| `akatikito/agent_loop.py` | Turn loop (LLM call → tool execution → anti-loop guardrails → budget/steps_left → final answer). |
| `akatikito/agent_dispatch.py` | Εκτέλεση εργαλείων (παράλληλη/σειριακή), approvals, spill-to-disk μεγάλων εξόδων (`tool_spill.py`). |
| `akatikito/agent_prompts.py` | Σύνθεση system prompt (mode, ενεργό Code Engine & μοντέλα, skills, μνήμες, κανόνες project). |
| `akatikito/agent_routing.py` | Smart routing μεταξύ βασικού, fast και smart μοντέλου (session-sticky για KV cache hits). |
| `akatikito/code_engine_orchestrator.py` | Ενορχήστρωση Classic vs Advanced Code Engine (έως 3 παράλληλοι βοηθοί/subtasks). |
| `akatikito/tool_search.py` | **Slim Core** (27 core εργαλεία στο `code` mode, -72% schema tokens) + δυναμικό `tool_search` ξεκλείδωμα. |
| `akatikito/tool_guardrails.py` | Anti-loop προστασία (repeat-read dedup, επαναλαμβανόμενα σφάλματα, coverage guards). |
| `akatikito/compaction.py` | Συμπίεση ιστορικού σε `.agent/context/` + ανάκληση μέσω `recall_context`. |
| `akatikito/modes.py` | Ορισμός modes (`ask`, `assistant`, `architect`, `code`, `debug`) και επιτρεπόμενων εργαλείων. |
| `akatikito/model.py` / `model_retry.py` / `streaming.py` | Providers (DeepSeek, OpenRouter, OpenAI, Anthropic, Ollama κ.ά.), retries, `reasoning_effort` & SSE streaming. |
| `akatikito/subtasks.py` / `agent_subtasks.py` | Απομονωμένοι βοηθοί (`run_subtask` / `run_subtasks`) με όρια tokens. |

---

## 3. Εργαλεία, Επεξεργασία, Web & Native Plugins

| Αρχείο | Ρόλος |
| --- | --- |
| `akatikito/tools.py` | Κεντρικό μητρώο `TOOL_SPECS` / `TOOL_HANDLERS`, `run_command` (με `expect` & auto-yield), file ops. |
| `akatikito/editing.py` | `edit_file` με fuzzy matching (indentation, unicode punctuation, trailing-ws, escape-drift), `changed_lines` & NO-OP guard. |
| `akatikito/reading.py` / `smart_read.py` / `searching.py` | Ανάγνωση αρχείων, σύμβολα AST (`syntax_index.py`), αναζήτηση στο project (`search_project`). |
| `akatikito/bg_processes.py` | Παρασκηνιακές διεργασίες (dev servers, auto-yield εντολών που τρέχουν >20s, ασφαλές stop). |
| `akatikito/network_tools.py` / `web_cache.py` / `browser_web.py` | `web_search` / `web_fetch` με single-flight TTL cache (15m) + JS/SPA rescue hint προς `browser_fetch`. |
| `akatikito/apk_builder.py` / `toolchain_env.py` | **5s Zero-Gradle Android APK Builder** (WebView, Native Java & Flutter, signed με persistent keystore). |
| `akatikito/clarify.py` | Διαδραστική κάρτα ερωτήσεων `clarify_user` (A/B/C/D + Other), per-session broker. |
| `akatikito/side_question.py` | `/btw` πλαϊνές ερωτήσεις (one-shot, tool-free) χωρίς να διακόπτεται το active turn ή το KV cache. |
| `akatikito/preview_server.py` | Jailed `/preview/*` static server για live game/app preview & inline screenshots. |
| `akatikito/tool_plugins.py` / `plugin_sdk.py` | Built-in & custom tool plugins (`build_web_apk`, media, PDF, Office, security auditor). |
| `akatikito/mcp_client.py` / `mcp_http.py` / `mcp_oauth.py` / `mcp_health.py` | Ενσωμάτωση εξωτερικών MCP servers (stdio + HTTP/SSE + OAuth + health probes). |
| `akatikito/git_tools.py` / `git_workflow.py` | Ασφαλείς ενέργειες Git (`git_status_diff`, `git_prepare_commit`, `git_commit`, draft PR). |
| `akatikito/security_auditor.py` / `disk_cleanup*.py` | Αμυντικός έλεγχος ασφάλειας κώδικα & καθαρισμός δίσκου με Safe Trash. |

---

## 4. Multi-Session Server, Ουρές & Απομόνωση

| Αρχείο | Ρόλος |
| --- | --- |
| `akatikito/app_api_server.py` | HTTP server, routing (`/api/*`, `/ui/*`, `/preview/*`, `/api/btw`, `/api/clarify`), `UI_ASSETS` whitelist. |
| `akatikito/app_api.py` | State container (`AppState`), διαχείριση ρυθμίσεων, ενεργού workspace & κύριων endpoints. |
| `akatikito/app_api_sessions.py` / `app_api_files.py` / `app_api_memory.py` / `app_api_ops.py` | Modular API handlers (sessions, αρχεία/diff, μνήμη, ops/doctor/updater). |
| `akatikito/session_runner.py` | Απομονωμένη εκτέλεση ανά καρτέλα (background runs, live event trail, parked runs, tab switch restore). |
| `akatikito/message_queue.py` | Per-session ουρά μηνυμάτων (Enter = `🧭 Steer`, `Queue`, `Now` άμεση αποστολή). |
| `akatikito/approvals.py` | Per-session έγκριση ευαίσθητων ενεργειών (επικίνδυνες εντολές / file ops). |
| `akatikito/process_lock.py` | Per-session file locks ώστε παράλληλες καρτέλες να μην μπλοκάρουν η μία την άλλη. |
| `akatikito/sessions.py` / `session_frame.py` | Αποθήκευση/φόρτωση ιστορικού συνεδριών. |
| `akatikito/mobile_bridge.py` / `gateway.py` / `acp_server.py` | Mobile companion bridge, Telegram/external gateway & Agent Client Protocol server. |

---

## 5. Μνήμη, Συνταγές (Skills) & Ασφάλεια

| Αρχείο | Ρόλος |
| --- | --- |
| `akatikito/memory_store.py` / `memory_central.py` / `memory_recall.py` / `memory_learn.py` | Κεντρική SQLite βάση μνήμης (`data/memory/memory.db`), ανάκληση & ελεγχόμενη εκμάθηση. |
| `akatikito/skills.py` / `skills_guard.py` / `skill_curator.py` | Built-in (locked), user & project `SKILL.md` συνταγές + στατικός έλεγχος ασφάλειας. |
| `akatikito/checkpoints.py` / `fs_snapshot.py` | Bare-git checkpoints (`.agent/checkpoints/objects.git`) για ασφαλές undo αλλαγών. |
| `akatikito/audit_log.py` | Hash-chained audit log (`.agent/audit.jsonl`) — δεν τροποποιείται ποτέ αυτόματα. |
| `akatikito/command_policy.py` / `injection_guard.py` / `redact.py` / `secret_store.py` | Πολιτική εντολών, προστασία prompt injection, masking API keys & ασφαλής αποθήκευση. |

---

## 6. Desktop UI (`akatikito/ui.html` + `akatikito/ui/`)

> **Χρυσός κανόνας προσθήκης νέου JS αρχείου:** Κάθε νέο `akatikito/ui/<name>.js` ΠΡΕΠΕΙ να δηλωθεί **και** στο `akatikito/ui.html` (`<script src="/ui/<name>.js">`) **και** στο `UI_ASSETS` του `akatikito/app_api_server.py`. Απαγορεύεται το `innerHTML` (μόνο `textContent` / DOM helpers).

| Κατηγορία | Αρχεία |
| --- | --- |
| **Chat & Document-Flow** | `chat.js`, `chat_pro.js`, `chat_pro.css`, `chat_ux.js`, `chat_ux.css`, `style.css` |
| **Multi-Session & Queue** | `session_tabs.js` (tabs, per-tab drafts, done toast, 120ms adaptive poll), `msg_queue.js` (Steer/Queue/`/btw`) |
| **Διαδραστικές Κάρτες & Preview** | `clarify_card.js` (A/B/C/D + Other), `live_preview.js` (inline screenshots + Desktop/Mobile 390×844 preview) |
| **Workspace, Files & Studio** | `files.js`, `attachments.js`, `studio.js`, `studio.css`, `projects_hub.js` |
| **Ρυθμίσεις, Μνήμη & Εργαλεία** | `settings.js` (providers, `reasoning_effort`, Code Engine), `code_engine.js`, `memory.js`, `learning.js` |
| **Υγεία, MCP & Συντήρηση** | `mcp_health.js`, `mcp_oauth.js`, `security_auditor.js`, `disk_cleanup.js` |

---

## 7. 🩺 Γιατρός (`Doctor`) — 26 Read-Only Έλεγχοι & Safe 1-Click Επισκευές

Εκτελείται από το UI ή από CLI (`python -m akatikito.doctor [--check-api] [--fix <id>] [--json]`):

- **Πυρήνας (`doctor.py`):** `json_integrity`, `mobile_sessions`, `mobile_port`, `orphan_locks`, `temp_partials`, `agent_backups`.
- **Σύστημα & Αποθήκευση (`doctor_checks.py`):** `python_packages`, `windows_shortcuts`, `uncertain_jobs`, `api_key_live`, `daily_budget`, `checkpoint_repo`, `disk_space`, `audit_chain`, `source_syntax`, `doc_index`, `memory_db`, `staged_attachments`, `desktop_hotkey_tray`.
- **v2.6 Υποσυστήματα (`doctor_checks_v26.py`):** `skills_security`, `context_archive`, `ui_assets` (έλεγχος όλων των JS/CSS & `node` syntax), `subagents_runtime` (Code Engine & API keys), `v26_subsystems` (`tool_search`, `clarify`, `preview_server`, `/btw`, `web_cache`), `android_apk_toolchain` (JDK + Android SDK + Flutter).
- **MCP (`doctor_checks_mcp.py`):** `mcp_servers`.

---

## 8. Κανόνες Ποιότητας (9/9 Gates) & Checklist Συντήρησης

Κάθε αλλαγή ελέγχεται αυτόματα από `python scripts/check.py --fast` (pre-commit) και πλήρες `pytest` (pre-push / CI):

1. **Ruff (`ruff.toml`)** — linting & imports.
2. **File-size ratchet** — όλα τα αρχεία `<= 800` γραμμές.
3. **Complexity & long-line ratchet** — Python & JS Cyclomatic Complexity `<= 20`, function length `<= 300`, nesting `<= 6`, line length `<= 200`.
4. **Hidden-error rules** — μηδέν σιωπηλά `except: pass` (`S110`), μηδέν broad `except Exception` (`BLE001`) σε νέα αρχεία, μηδέν `innerHTML` σε νέα JS, μηδέν `time.sleep()` σε tests (`AK-TEST-SLEEP`).
5. **Footgun checks** — case collisions, large blobs, hardcoded paths, Windows subprocess flags, UTF-8 CLI.
6. **Supply-chain pins** — SHA-pinned GitHub Actions & bounded requirements.
7. **Release & docs-drift** — κάθε νέο πεδίο στο `Settings` (`akatikito/settings.py`) πρέπει να τεκμηριώνεται στο `docs/SETTINGS.md`.
8. **UI JS syntax** — `node` syntax validation σε όλα τα `akatikito/ui/*.js`.
9. **Node UI tests** — 26 σουίτες (`tests/test_*_ui.cjs`) + ~1.200+ `pytest` tests (`tests/test_*.py`).

### Γρήγορο Checklist πριν από κάθε Commit
- [ ] Νέο εργαλείο; Πρόσθεσέ το σε `tools.py`/`tool_plugins.py`, δήλωσέ το στο `modes.py` (και αν είναι core ή deferred στο `tool_search.py`), γράψε unit test.
- [ ] Νέο `Settings` πεδίο; Τεκμηρίωσέ το στο `docs/SETTINGS.md`.
- [ ] Νέο UI JS αρχείο; Δήλωσέ το σε `ui.html` **και** `app_api_server.py` (`UI_ASSETS`) + γράψε `.cjs` UI test.
- [ ] Τρέξε `pytest <νέο_test>` και `python scripts/check.py --fast` (ποτέ `--no-verify`).
