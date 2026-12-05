# Settings Reference — Akatikito AI

Every persisted field in `akatikito/settings.py::Settings` (`data/settings.json`).
Checked automatically against `Settings` by `scripts/release_check.py` (Q11 docs-drift gate).

| Field | Default | Purpose |
|---|---|---|
| `provider` | `"DeepSeek"` | Active primary AI provider name. |
| `base_url` | `""` | Custom OpenAI-compatible endpoint URL (optional). |
| `model` | `""` | Active primary model identifier. |
| `fast_provider` | `""` | Smart-routing provider for fast/simple tasks. |
| `fast_model` | `""` | Smart-routing model for fast/simple tasks. |
| `smart_provider` | `""` | Smart-routing provider for complex coding/analysis tasks. |
| `smart_model` | `""` | Smart-routing model for complex tasks. |
| `fallback_provider` | `""` | Explicit fallback provider used on 429/5xx retries (B3). |
| `fallback_model` | `""` | Explicit fallback model identifier (B3). |
| `code_engine_mode` | `"advanced"` | Code Engine orchestration mode: `"classic"` (single-agent) or `"advanced"` (Hybrid Architect + Fast Workers). |
| `code_engine_workers` | `3` | Maximum parallel fast workers (`1`–`3`) used by Advanced Code Engine. |
| `max_steps` | `50` | Maximum agent tool-loop iterations per turn. |
| `verify_command` | `""` | Verification command run after edits (e.g. `pytest`). |
| `project` | `""` | Active workspace directory path. |
| `keys` | `{}` | DPAPI/masked API keys keyed by provider name. |
| `models` | `{}` | Remembered default model per provider. |
| `key_origins` | `{}` | Expected API base host per provider (prevents cross-host key leaks). |
| `autonomous` | `False` | When `True`, skips owner approval prompts for commands/writes. |
| `cautious_edits` | `False` | When `True`, requires approval even for ordinary workspace edits. |
| `auto_apply_memory` | `True` | Hermes/MEU-style direct memory writes for `remember`/`propose_memory` (always filtered by `memory_guard`). |
| `allow_external_files` | `True` | Hermes/MEU-style permission to inspect/edit normal user files outside the project folder while still protecting OS & credential paths (`file_safety.py`). |
| `auto_learn_skills` | `True` | MEU-style free skill creation: lets the live agent save new reusable skills via `propose_skill` without requiring 2+ prior workflow repeats (still guarded by `skills_guard`). |
| `advanced_view` | `False` | Toggles Simple vs Pro UI layout. |
| `advanced_features` | `[]` | Opt-in high-risk features gated by `advanced.py` (`self_update`, `subtasks`, `git`). |
| `daily_budget` | `0.0` | Daily USD spend cap (`0.0` = unlimited). |
| `model_prices` | `{}` | Custom per-model input/output/cached token prices. |
| `vision_models` | `[]` | Model IDs explicitly enabled for image attachments. |
| `checkpoints` | `True` | Enables local bare-Git undo checkpoints before edits. |
| `allowed_commands` | `[]` | Owner-approved shell commands allowed without re-prompting. |
| `voice_model` | `"base"` | Local Faster-Whisper speech-to-text model size. |
| `voice_language` | `"el"` | Speech-to-text recognition language code. |
| `ui_language` | `"el"` | UI & assistant language (`el`, `en`, `ru`, `fr`, `de`, `es`). |
| `ui_theme` | `"dark"` | Visual theme (`dark` or `light`). |
| `ui_font_size` | `14` | Chat/editor base font size in pixels (`12`–`20`). |
| `sidebar_collapsed` | `False` | Persists collapsible left sidebar state (`Ctrl+\`). |
| `recent_projects` | `[]` | Recently opened project folders (also Mobile Bridge allowlist). |
| `global_hotkey` | `"Alt+Space"` | Windows global shortcut to focus/toggle the desktop window. |
| `background_mode` | `False` | Enables 24/7 headless background service for scheduled tasks & channels (L2). |
| `background_autostart` | `False` | Registers Akatikito background service in Windows user Startup (HKCU Run) (L2). |
| `background_service` | `False` | Single toggle in Settings to run the 24/7 background service & Windows autostart (requires `daily_budget > 0`) (G2). |
| `notes_folder` | `""` | Optional Obsidian/Markdown notes vault folder (empty = disabled) (L5). |
| `projects_root` | `""` | Optional base Projects Hub folder where new isolated project subfolders are created (empty = `~/Documents/Akatikito Projects`). |
| `onboarding_complete` | `False` | Marks first-run onboarding wizard completion. |
| `warning` | `""` | Transient non-persisted warning banner when loading a corrupted file. |

- `reasoning_effort` (`""` | `"low"` | `"medium"` | `"high"`): Controls model reasoning depth sent to OpenAI-compatible reasoning models (toggled from the topbar pill).
- `turn_budget_seconds` (`int`, default `600`, `0` = off): Wall-clock deadline per turn (seconds) with an automatic wrap-up nudge at 85% elapsed time; pairs with progress-gated step auto-extension (up to 200 steps) so large multi-round app builds finish cleanly without hitting an artificial 50-step wall.
- `max_steps_ceiling` (`int`, default `200`, clamp `50`-`500`): ανώτατο όριο βημάτων όταν η παρτίδα αυτοεπεκτείνεται ανά +50 όσο υπάρχει πραγματική πρόοδος· μοιράζεται το default με το `Config` (ενιαίο σημείο αλήθειας).
- `auto_compact_threshold` (`float`, default `0.50`, εύρος `0.0` = off ή `0.20`–`0.95`): ποσοστό του παραθύρου μοντέλου στο οποίο ενεργοποιείται η αυτόματη συμπίεση ιστορικού (`0.50` = 50% του window). Ενιαία πηγή αλήθειας για το UI.
- `context_active_max_bytes` (`int`, default `0`, deprecated): παλαιό όριο ενεργού ιστορικού σε bytes — αντικαταστάθηκε από το `auto_compact_threshold` και μηδενίζεται αυτόματα κατά το migration.
