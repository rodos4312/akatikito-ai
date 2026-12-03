"""Defensive Security & Secret Auditor (100% read-only): Code/Secrets SAST, OSV CVEs, Local Ports & Passive Web TLS."""
from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_SCAN_FILES = 1500
MAX_FILE_BYTES = 512 * 1024
MAX_FINDINGS = 120
_SKIP_DIRS = frozenset({
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "build", "dist", ".dart_tool", ".gradle",
})
_CODE_EXTS = frozenset({
    ".py", ".js", ".ts", ".jsx", ".tsx", ".cjs", ".mjs", ".html", ".htm", ".css",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".env", ".sh", ".ps1",
    ".dart", ".kt", ".java", ".go", ".rs", ".php", ".rb", ".sql", ".xml",
})

_SECRET_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("SEC-KEY-OPENAI", "critical", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b"), "Πιθανό OpenAI API Key"),
    ("SEC-KEY-ANTHROPIC", "critical", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"), "Πιθανό Anthropic API Key"),
    ("SEC-KEY-GOOGLE", "critical", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "Πιθανό Google API Key"),
    ("SEC-KEY-GITHUB", "critical", re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{30,})\b"), "Πιθανό GitHub Token"),
    ("SEC-KEY-AWS", "critical", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "Πιθανό AWS Access Key ID"),
    ("SEC-KEY-SLACK", "high", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{16,}\b"), "Πιθανό Slack Token"),
    ("SEC-PRIVATE-KEY", "critical", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Ενσωματωμένο Private Key"),
)

_SAST_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("SAST-EVAL", "high", re.compile(r"\b(?:eval|exec)\s*\("), "Χρήση eval()/exec() (κίνδυνος code injection)"),
    ("SAST-PICKLE", "high", re.compile(r"\bpickle\.loads?\s*\("), "Χρήση pickle.load() σε μη έμπιστα δεδομένα"),
    ("SAST-YAML", "high", re.compile(r"\byaml\.load\s*\([^)]*\)(?!.*SafeLoader)"), "yaml.load() χωρίς SafeLoader"),
    ("SAST-SHELL-TRUE", "high", re.compile(r"\bsubprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True"), "subprocess με shell=True (command injection)"),
    ("SAST-OS-SYSTEM", "medium", re.compile(r"\bos\.system\s*\("), "Χρήση os.system() — προτίμησε subprocess list args"),
    ("SAST-VERIFY-FALSE", "high", re.compile(r"\bverify\s*=\s*False\b"), "Απενεργοποιημένος έλεγχος TLS (verify=False)"),
    ("SAST-XSS-DOM", "medium", re.compile(r"\b(?:innerHTML|outerHTML|dangerouslySetInnerHTML)\b"), "Πιθανό DOM XSS (προτίμησε textContent)"),
    ("SAST-CORS-STAR", "medium", re.compile(r"Access-Control-Allow-Origin['\"]?\s*[:=]\s*['\"]\*['\"]"), "Ανοιχτό CORS wildcard (*)"),
    ("SAST-WEAK-HASH", "low", re.compile(r"\bhashlib\.(?:md5|sha1)\s*\("), "Αδύναμο hash MD5/SHA1 (μην το χρησιμοποιείς για κωδικούς)"),
)

_SENSITIVE_PORTS: dict[int, str] = {
    22: "SSH", 23: "Telnet", 445: "Windows SMB", 1433: "MSSQL",
    3306: "MySQL", 3389: "Windows RDP", 5432: "PostgreSQL", 6379: "Redis", 27017: "MongoDB",
}


def _mask_secret(raw: str) -> str:
    s = raw.strip()
    if len(s) <= 8:
        return "***"
    return f"{s[:4]}…{s[-3:]}"


def _scan_file_lines(fpath: Path, rel: str, findings: list[dict[str, Any]]) -> None:
    try:
        if fpath.stat().st_size > MAX_FILE_BYTES:
            return
        text = fpath.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return
    is_test = rel.startswith("tests/") or "/test_" in rel or rel.endswith((".test.js", ".test.ts", ".cjs"))
    for lineno, line in enumerate(text.splitlines(), 1):
        if len(findings) >= MAX_FINDINGS:
            return
        for rule_id, sev, rx, msg in _SECRET_RULES:
            m = rx.search(line)
            if m:
                findings.append({
                    "rule": rule_id, "severity": sev, "file": rel, "line": lineno,
                    "message": msg, "snippet": _mask_secret(m.group(0)),
                })
        if is_test:
            continue
        for rule_id, sev, rx, msg in _SAST_RULES:
            if rx.search(line):
                findings.append({
                    "rule": rule_id, "severity": sev, "file": rel, "line": lineno,
                    "message": msg, "snippet": line.strip()[:90],
                })


def audit_code_and_secrets(project_root: Path) -> dict[str, Any]:
    """Read-only static scan of *project_root* for secrets and dangerous patterns."""
    root = Path(project_root).resolve()
    if not root.is_dir():
        return {"ok": False, "error": "Ο φάκελος project δεν βρέθηκε."}
    findings: list[dict[str, Any]] = []
    files_scanned = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        cur = Path(dirpath)
        for fname in sorted(filenames):
            if files_scanned >= MAX_SCAN_FILES or len(findings) >= MAX_FINDINGS:
                break
            fpath = cur / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            rel = fpath.relative_to(root).as_posix()
            if fname == ".env" or fname.startswith(".env."):
                if not fname.endswith((".example", ".sample", ".template")):
                    findings.append({
                        "rule": "SEC-ENV-FILE", "severity": "high", "file": rel, "line": 1,
                        "message": "Αρχείο .env στο project — βεβαιώσου ότι είναι στο .gitignore.", "snippet": fname,
                    })
            if fpath.suffix.lower() not in _CODE_EXTS:
                continue
            files_scanned += 1
            _scan_file_lines(fpath, rel, findings)

    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    return {
        "ok": True, "project": str(root), "files_scanned": files_scanned,
        "findings": findings, "counts": counts, "total": len(findings),
    }


def _collect_packages(project_root: Path) -> list[dict[str, str]]:
    pkgs: list[dict[str, str]] = []
    req = project_root / "requirements.txt"
    if req.is_file():
        for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.split("#", 1)[0].strip()
            m = re.match(r"^([A-Za-z0-9_.-]+)==([A-Za-z0-9_.-]+)$", line)
            if m:
                pkgs.append({"ecosystem": "PyPI", "name": m.group(1), "version": m.group(2)})
    pkg_json = project_root / "package.json"
    if pkg_json.is_file():
        with contextlib.suppress(OSError, ValueError):
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            for section in ("dependencies", "devDependencies"):
                for name, ver in (data.get(section) or {}).items():
                    clean_ver = re.sub(r"^[\^~>=<\s]+", "", str(ver or "")).strip()
                    if re.match(r"^\d+\.\d+", clean_ver):
                        pkgs.append({"ecosystem": "npm", "name": str(name), "version": clean_ver})
    return pkgs[:60]


def audit_dependencies_osv(project_root: Path, *, online: bool = True) -> dict[str, Any]:
    """Check pinned PyPI/npm packages against Google's public OSV.dev vulnerability database."""
    pkgs = _collect_packages(Path(project_root))
    if not pkgs:
        return {"ok": True, "checked": 0, "vulnerabilities": [], "note": "Δεν βρέθηκαν pinned πακέτα (requirements.txt / package.json)."}
    if not online:
        return {"ok": True, "checked": len(pkgs), "vulnerabilities": [], "offline": True}
    payload = json.dumps({
        "queries": [{"package": {"name": p["name"], "ecosystem": p["ecosystem"]}, "version": p["version"]} for p in pkgs]
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.osv.dev/v1/querybatch",
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "Akatikito-SecurityAuditor/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 — hardcoded https://api.osv.dev
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"ok": False, "checked": len(pkgs), "error": f"OSV.dev μη διαθέσιμο: {exc}", "vulnerabilities": []}

    vulns: list[dict[str, Any]] = []
    for pkg, res in zip(pkgs, data.get("results") or []):
        for v in (res.get("vulns") or [])[:5]:
            vulns.append({
                "package": pkg["name"], "version": pkg["version"], "ecosystem": pkg["ecosystem"],
                "id": str(v.get("id") or ""), "modified": str(v.get("modified") or ""),
            })
    return {"ok": True, "checked": len(pkgs), "vulnerabilities": vulns, "total": len(vulns)}


def _parse_windows_netstat(output: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        local_addr = parts[1]
        pid = parts[4]
        host, _, port_s = local_addr.rpartition(":")
        if not port_s.isdigit():
            continue
        port = int(port_s)
        key = (host, port, pid)
        if key in seen:
            continue
        seen.add(key)
        exposed = host in ("0.0.0.0", "[::]", "::", "*")
        risk = "high" if (exposed and port in _SENSITIVE_PORTS) else ("medium" if exposed else "info")
        rows.append({
            "host": host, "port": port, "pid": pid, "exposed_lan": exposed,
            "service": _SENSITIVE_PORTS.get(port, ""), "risk": risk,
        })
    rows.sort(key=lambda r: (0 if r["risk"] == "high" else (1 if r["risk"] == "medium" else 2), r["port"]))
    return rows[:80]


def audit_local_ports() -> dict[str, Any]:
    """Self-audit of TCP listening ports strictly on this local machine."""
    if os.name == "nt":
        cmd = ["netstat", "-ano", "-p", "tcp"]
    else:
        cmd = ["ss", "-tln"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": str(exc), "ports": []}
    ports = _parse_windows_netstat(proc.stdout) if os.name == "nt" else []
    exposed = sum(1 for p in ports if p["exposed_lan"])
    return {"ok": True, "ports": ports, "total": len(ports), "exposed_lan_count": exposed}


def _assert_public_host(hostname: str) -> None:
    if not hostname or hostname.lower() in ("localhost", "localhost.localdomain"):
        raise ValueError("Επιτρέπεται έλεγχος μόνο σε δημόσια domain (όχι localhost/εσωτερικές IP).")
    try:
        infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Αδυναμία επίλυσης domain '{hostname}': {exc}") from exc
    for info in infos:
        ip_str = info[4][0]
        ip = ipaddress.ip_address(ip_str)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ValueError(f"Απορρίφθηκε ιδιωτική/τοπική διεύθυνση IP ({ip_str}) για προστασία SSRF.")


def _check_tls_expiry(hostname: str, port: int) -> dict[str, Any]:
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((hostname, port), timeout=6) as sock, ctx.wrap_socket(sock, server_hostname=hostname) as ssock:
            cert = ssock.getpeercert() or {}
            not_after = str(cert.get("notAfter") or "")
            days_left = None
            if not_after:
                dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                days_left = (dt - datetime.now(timezone.utc)).days
            return {"valid": True, "days_left": days_left, "not_after": not_after, "protocol": ssock.version() or ""}
    except (OSError, ssl.SSLError, ValueError) as exc:
        return {"valid": False, "error": str(exc), "days_left": None}


def _score_to_grade(score: int) -> str:
    for threshold, letter in ((95, "A+"), (85, "A"), (70, "B"), (55, "C"), (40, "D")):
        if score >= threshold:
            return letter
    return "F"


def _evaluate_web_headers(headers: dict[str, str], is_https: bool, tls: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
    has_xfo = "x-frame-options" in headers or "frame-ancestors" in headers.get("content-security-policy", "")
    rules = [
        ("HTTPS / TLS", is_https and tls.get("valid") is True, 25, "Ενεργοποίησε έγκυρο HTTPS/TLS πιστοποιητικό."),
        ("Strict-Transport-Security", "strict-transport-security" in headers, 15, "Πρόσθεσε header HSTS."),
        ("Content-Security-Policy", "content-security-policy" in headers, 20, "Όρισε Content-Security-Policy κατά XSS."),
        ("X-Frame-Options", has_xfo, 10, "Πρόσθεσε X-Frame-Options: DENY/SAMEORIGIN."),
        ("X-Content-Type-Options", headers.get("x-content-type-options", "").lower() == "nosniff", 10, "Πρόσθεσε X-Content-Type-Options: nosniff."),
        ("Referrer-Policy", "referrer-policy" in headers, 10, "Πρόσθεσε Referrer-Policy."),
        ("Permissions-Policy", "permissions-policy" in headers, 10, "Πρόσθεσε Permissions-Policy."),
    ]
    score = sum(pts for _, ok, pts, _ in rules if ok)
    checks = [{"name": n, "ok": ok, "tip": "" if ok else tip} for n, ok, _, tip in rules]
    return score, checks


def audit_web_posture(url: str) -> dict[str, Any]:
    """Strictly passive HTTP security header & TLS posture audit (never sends exploit payloads)."""
    raw = str(url or "").strip()
    if raw and not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {"ok": False, "error": "Δώσε έγκυρο URL (π.χ. https://example.com)."}
    try:
        _assert_public_host(parsed.hostname)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    req = urllib.request.Request(raw, headers={"User-Agent": "Akatikito-PassivePostureCheck/1.0"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 — validated scheme & public IP
            final_url, status_code = resp.geturl(), resp.status
            headers = {k.lower(): v for k, v in resp.headers.items()}
    except (urllib.error.URLError, OSError) as exc:
        return {"ok": False, "error": f"Αποτυχία σύνδεσης: {exc}"}

    fp = urllib.parse.urlsplit(final_url)
    is_https = fp.scheme == "https"
    tls = _check_tls_expiry(fp.hostname or parsed.hostname, fp.port or 443) if is_https else {"valid": False, "error": "HTTP χωρίς HTTPS"}
    score, checks = _evaluate_web_headers(headers, is_https, tls)
    leaks = {k: headers[k] for k in ("server", "x-powered-by") if k in headers}
    return {
        "ok": True, "url": final_url, "status_code": status_code, "score": score,
        "grade": _score_to_grade(score), "tls": tls, "leaks": leaks, "checks": checks,
    }


def tool_security_audit(ws, action: str = "code", url: str = "") -> str:
    """Read-only Agent tool handler for defensive security auditing."""
    act = str(action or "code").strip().lower()
    if act == "code":
        rep = audit_code_and_secrets(ws.root)
        c = rep.get("counts", {})
        hdr = (
            f"🛡️ Security & Secret Audit ({rep.get('files_scanned', 0)} αρχεία): {rep.get('total', 0)} ευρήματα "
            f"(Critical:{c.get('critical', 0)}, High:{c.get('high', 0)}, Med:{c.get('medium', 0)}, Low:{c.get('low', 0)})"
        )
        lines = [hdr]
        for f in (rep.get("findings") or [])[:15]:
            lines.append(f"- [{f['severity'].upper()}] {f['file']}:{f['line']} ({f['rule']}): {f['message']}")
        return "\n".join(lines)
    if act == "deps":
        rep = audit_dependencies_osv(ws.root)
        if not rep.get("ok"):
            return f"⚠️ {rep.get('error')}"
        vulns = rep.get("vulnerabilities") or []
        if not vulns:
            return f"✅ Ελέγχθηκαν {rep.get('checked', 0)} πακέτα στο OSV.dev — δεν βρέθηκαν γνωστά CVEs."
        return "\n".join([f"⚠️ Βρέθηκαν {len(vulns)} CVEs:"] + [f"- {v['package']}=={v['version']}: {v['id']}" for v in vulns[:15]])
    if act == "ports":
        rep = audit_local_ports()
        return f"🔌 Ανοιχτές τοπικές θύρες: {rep.get('total', 0)} (εκτεθειμένες σε LAN 0.0.0.0: {rep.get('exposed_lan_count', 0)})."
    if act == "web":
        rep = audit_web_posture(url)
        if not rep.get("ok"):
            return f"⚠️ {rep.get('error')}"
        return f"🌐 Web Posture {rep['url']}: Grade {rep['grade']} ({rep['score']}/100), TLS valid={rep['tls'].get('valid')}."
    return "ΣΦΑΛΜΑ: Χρησιμοποίησε action='code', 'deps', 'ports', ή 'web'."
