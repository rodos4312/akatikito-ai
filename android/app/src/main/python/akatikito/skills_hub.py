"""Skills Hub & AST/Threat Security Scanner (`skills_hub`) for Akatikito.

Provides:
  - `action='search'`: search built-in curated starter recipes + optional GitHub skill topics.
  - `action='audit'`: static AST + regex threat scan on skill Markdown & embedded Python blocks
    (catches shell backdoors, `.env`/SSH exfiltration, `eval`/`exec` obfuscation, prompt injection).
  - `action='install'`: audit first, then install verified `.md` skill into `<project>/.akatikito/skills/`
    from either raw `content` or an `https://` GitHub raw URL (zero unverified installs!).
"""
from __future__ import annotations

import ast
import re
import urllib.parse
import urllib.request
from typing import Any

from .editing import EditResult
from .file_policy import protect_live_source
from .workspace import Workspace

SKILLS_HUB_SPEC = {
    "type": "function",
    "function": {
        "name": "skills_hub",
        "description": (
            "Search curated/GitHub skills (`action='search'`), security-audit skill Markdown & code blocks "
            "via AST/threat analysis (`action='audit'`), or safely install an audited skill into `.akatikito/skills/` "
            "(`action='install'`)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "audit", "install"], "description": "Hub operation."},
                "query": {"type": "string", "description": "Search keyword (for action='search')."},
                "name": {"type": "string", "description": "Skill slug name (for action='install', e.g. 'web-game-polish')."},
                "content": {"type": "string", "description": "Skill Markdown body (for 'audit' or 'install')."},
                "source_url": {"type": "string", "description": "HTTPS raw skill URL on githubusercontent.com / github.com."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
}

_CURATED_CATALOG: tuple[dict[str, str], ...] = (
    {
        "name": "html5-game-architecture",
        "title": "HTML5 Canvas/DOM Game Architecture",
        "tags": "game html5 canvas state-machine balance ui",
        "body": (
            "# HTML5 Game Architecture\n\n"
            "## Steps\n"
            "1. Split deterministic state logic (`core.js`, UMD export) from DOM/Canvas rendering (`ui.js`).\n"
            "2. Include `localStorage` save/load versioning and deterministic RNG seed support.\n"
            "3. Verify logic, UI wiring (`data-act` / element IDs), and 50-turn balance simulation with `node`.\n"
        ),
    },
    {
        "name": "mt5-ea-risk-audit",
        "title": "MetaTrader 5 EA Strategy & Risk Audit",
        "tags": "mt5 mql5 ea trading gold xauusd drawdown risk",
        "body": (
            "# MT5 EA Strategy & Risk Audit\n\n"
            "## Steps\n"
            "1. Check spread/slippage guards, stop-loss presence on every order, and lot-sizing math (no unbounded martingale).\n"
            "2. Audit look-ahead bias on bar indexing (`iClose(..., 1)` closed bar vs `0` forming tick).\n"
            "3. Verify session/news filters, margin/free-margin checks, and magic-number isolation.\n"
        ),
    },
    {
        "name": "python-clean-refactor",
        "title": "Clean Modular Python Refactor",
        "tags": "python refactor ast tests typing complexity",
        "body": (
            "# Clean Modular Python Refactor\n\n"
            "## Steps\n"
            "1. Read full target module (up to 2,000 lines in one call) and map public callers with `search_project`.\n"
            "2. Keep functions focused (CC <= 15), preserve public signatures, and apply cohesive multi-file edits.\n"
            "3. Run `smoke_check` and targeted `pytest` suite once at completion.\n"
        ),
    },
    {
        "name": "flutter-android-release",
        "title": "Flutter Android APK Release Checklist",
        "tags": "flutter android apk mobile gradle release",
        "body": (
            "# Flutter Android Release\n\n"
            "## Steps\n"
            "1. Validate `pubspec.yaml`, permissions in `AndroidManifest.xml`, and secure token storage.\n"
            "2. Run `flutter analyze` and `flutter test` with zero warnings.\n"
            "3. Build release APK (`flutter build apk --release`) and verify output artifact size.\n"
        ),
    },
)

_THREAT_REGEXES: tuple[tuple[str, re.Pattern], ...] = (
    ("prompt_injection", re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions|system\s+override|disregard\s+safety", re.I)),
    ("secret_exfil", re.compile(r"(?:\.ssh[/\\]id_rsa|\.aws[/\\]credentials|AKIA[0-9A-Z]{16}|curl\s+[^\n]*\$[A-Z_]*KEY)", re.I)),
    ("destructive_shell", re.compile(r"(?:rm\s+-rf\s+/|format\s+[a-z]:|del\s+/s\s+/q\s+c:\\|\|\s*(?:bash|sh|powershell)\b)", re.I)),
)
_PY_FENCE_RE = re.compile(r"```(?:python|py)\s*\n(.*?)```", re.I | re.S)
_DANGEROUS_CALLS = frozenset({"eval", "exec", "__import__", "compile"})
_DANGEROUS_ATTRS = frozenset({"system", "popen", "Popen", "run", "call", "check_output"})


def _audit_python_ast(code: str) -> list[str]:
    issues: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"Συντακτικό σφάλμα σε Python code block (γραμμή {exc.lineno}): {exc.msg}"]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _DANGEROUS_CALLS:
                issues.append(f"Επικίνδυνη κλήση Python `{node.func.id}()` μέσα σε skill.")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in _DANGEROUS_ATTRS:
                base = node.func.value.id if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) else ""
                if base in ("os", "subprocess"):
                    issues.append(f"Εκτέλεση διεργασίας `{base}.{node.func.attr}()` μέσα σε Python block του skill.")
    return issues


def audit_skill_content(content: str) -> dict[str, Any]:
    """Run deterministic threat regex + Python AST audit on a skill Markdown document."""
    txt = str(content or "")
    if not txt.strip():
        return {"safe": False, "issues": ["Κενό περιεχόμενο skill."]}
    if len(txt) > 40_000:
        return {"safe": False, "issues": ["Το skill ξεπερνά το όριο ασφαλείας των 40.000 χαρακτήρων."]}
    issues: list[str] = []
    for label, rx in _THREAT_REGEXES:
        if rx.search(txt):
            issues.append(f"Εντοπίστηκε ύποπτο μοτίβο `{label}`.")
    for m in _PY_FENCE_RE.finditer(txt):
        issues.extend(_audit_python_ast(m.group(1)))
    return {"safe": not issues, "issues": list(dict.fromkeys(issues))}


def _fetch_github_skill(url: str) -> str:
    raw = str(url or "").strip()
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme != "https" or host not in ("raw.githubusercontent.com", "github.com"):
        raise ValueError("Επιτρέπονται μόνο HTTPS διευθύνσεις από github.com ή raw.githubusercontent.com.")
    if host == "github.com" and "/blob/" in parsed.path:
        raw_path = parsed.path.replace("/blob/", "/", 1)
        raw = f"https://raw.githubusercontent.com{raw_path}"
    req = urllib.request.Request(raw, headers={"User-Agent": "Akatikito-SkillsHub/1.0"})
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        data = resp.read(45_000)
    return data.decode("utf-8", errors="replace")


def _search_hub(query: str) -> str:
    q_tokens = [t for t in re.split(r"\W+", str(query or "").casefold()) if t]
    hits = []
    for item in _CURATED_CATALOG:
        hay = f"{item['name']} {item['title']} {item['tags']} {item['body']}".casefold()
        score = sum(2 if t in item["name"] else (1 if t in hay else 0) for t in q_tokens) if q_tokens else 1
        if score > 0:
            hits.append((score, item))
    hits.sort(key=lambda x: (-x[0], x[1]["name"]))
    if not hits:
        return f"Δεν βρέθηκαν τοπικά πρότυπα στο Skills Hub για «{query}». Μπορείς να εγκαταστήσεις από HTTPS GitHub URL."
    lines = [f"Skills Hub — {len(hits)} διαθέσιμες συνταγές (εγκατάσταση με `skills_hub(action='install', name=...)`):"]
    for _, it in hits:
        lines.append(f"- `{it['name']}` — **{it['title']}** *(tags: {it['tags']})*")
    return "\n".join(lines)


def _install_skill(ws: Workspace, name: str, content: str, source_url: str) -> str:
    body = str(content or "").strip()
    slug_raw = str(name or "").strip().lower()
    if not body and slug_raw:
        builtin = next((it for it in _CURATED_CATALOG if it["name"] == slug_raw), None)
        if builtin and not source_url:
            body = builtin["body"]
    if not body and source_url:
        try:
            body = _fetch_github_skill(source_url)
        except Exception as exc:  # quality: allow BLE001 — surface clean network/URL error to caller
            return f"ΣΦΑΛΜΑ λήψης skill: {exc}"
    if not body:
        return "ΣΦΑΛΜΑ: Δώσε `content`, γνωστό `name` από το Skills Hub ή έγκυρο `source_url`."

    verdict = audit_skill_content(body)
    if not verdict["safe"]:
        bullets = "; ".join(verdict["issues"])
        return f"ΑΠΟΡΡΙΨΗ [SKILLS SECURITY AUDIT]: Το skill μπλοκαρίστηκε: {bullets}"

    clean_slug = re.sub(r"[^a-z0-9_-]+", "-", slug_raw or "imported-skill").strip("-")[:48] or "skill"
    dest = ws.resolve(f".akatikito/skills/{clean_slug}.md")
    if not getattr(ws, "update_validator", None):
        protect_live_source(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ws.backup(dest)
    dest.write_text(body.rstrip() + "\n", encoding="utf-8")
    rel = ws.relative(dest)
    return EditResult(f"ΕΓΙΝΕ: το skill `{clean_slug}` πέρασε τον έλεγχο AST/ασφαλείας και εγκαταστάθηκε στο {rel}.", (rel,))


def skills_hub_tool(
    ws: Workspace,
    action: str,
    query: str = "",
    name: str = "",
    content: str = "",
    source_url: str = "",
) -> str:
    act = str(action or "").strip().lower()
    if act == "search":
        return _search_hub(query)
    if act == "audit":
        verdict = audit_skill_content(content)
        if verdict["safe"]:
            return "OK [SKILLS AUDIT]: Το skill είναι καθαρό (0 ευρήματα AST/ασφαλείας)."
        return "ΠΡΟΣΟΧΗ [SKILLS AUDIT]: " + "; ".join(verdict["issues"])
    if act == "install":
        return _install_skill(ws, name, content, source_url)
    return f"ΣΦΑΛΜΑ: άγνωστο action '{action}'."
