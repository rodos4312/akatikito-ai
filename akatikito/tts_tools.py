"""Text-to-Speech (TTS) audio file synthesis tool (`text_to_speech`).

Uses OpenAI-compatible `/v1/audio/speech` when an OpenAI-compatible audio endpoint & key
are configured, with an offline Windows SAPI (`System.Speech.Synthesis`) `.wav` fallback
requiring zero API keys or extra dependencies.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

TTS_SPEC = {
    "type": "function",
    "function": {
        "name": "text_to_speech",
        "description": (
            "Generate a spoken audio file (.mp3 or .wav) from text inside the workspace. "
            "Uses configured OpenAI audio endpoint when available, else Windows offline speech synthesis."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Spoken text to synthesize (max 4000 chars)."},
                "output_path": {"type": "string", "description": "Output workspace path (.mp3 or .wav)."},
                "voice": {"type": "string", "description": "Voice hint (e.g. alloy, nova, el, en)."},
            },
            "required": ["text"],
            "additionalProperties": False,
        },
    },
}


def _openai_tts_endpoint(ws: Any) -> tuple[str, str] | None:
    env_key = os.getenv("OPENAI_API_KEY", "").strip()
    if env_key:
        return "https://api.openai.com/v1", env_key
    cfg = getattr(ws, "config", None)
    base = str(getattr(cfg, "base_url", "") or "").strip()
    key = str(getattr(cfg, "api_key", "") or "").strip()
    host = (urlsplit(base).hostname or "").lower()
    if host == "api.openai.com" and key:
        return base.rstrip("/"), key
    return None


def _synthesize_openai_audio(base_url: str, api_key: str, text: str, voice: str) -> bytes:
    clean_voice = voice if voice in ("alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer") else "alloy"
    payload = json.dumps({"model": "gpt-4o-mini-tts", "input": text, "voice": clean_voice}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/audio/speech",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45.0) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:240]}") from exc


def _synthesize_windows_wav(text: str, dest: Path, voice_hint: str) -> None:
    if os.name != "nt":
        raise RuntimeError("Offline SAPI TTS απαιτεί Windows ή OpenAI API key.")
    safe_out = str(dest).replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$t = [Console]::In.ReadToEnd(); "
        f"$s.SetOutputToWaveFile('{safe_out}'); "
        "$s.Speak($t); $s.Dispose()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        input=text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        raise RuntimeError((proc.stderr or proc.stdout or "SAPI synthesis failed")[:240])


def text_to_speech_tool(ws, text: str, output_path: str = "", voice: str = "") -> str:
    """Synthesize spoken audio into workspace media file safely."""
    from .tools import _protect_live_source

    clean_text = " ".join(str(text or "").split())[:4000]
    if not clean_text:
        return "ΣΦΑΛΜΑ: Δώσε κείμενο για μετατροπή σε ομιλία."
    endpoint = _openai_tts_endpoint(ws)
    default_ext = ".mp3" if endpoint else ".wav"
    digest = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()[:10]
    rel_out = str(output_path or f"media/tts-{digest}{default_ext}").strip()
    target = ws.resolve(rel_out)
    _protect_live_source(target)
    if target.suffix.lower() not in (".mp3", ".wav", ".opus"):
        return "ΣΦΑΛΜΑ: Το output_path πρέπει να τελειώνει σε .mp3, .wav ή .opus."
    prev = target.read_bytes() if target.is_file() else None
    guard = getattr(ws, "write_guard", None)
    if guard:
        guard(target, "[Υπάρχον αρχείο ήχου]" if prev is not None else "", "[Δημιουργία αρχείου φωνής TTS]")

    target.parent.mkdir(parents=True, exist_ok=True)
    if endpoint and target.suffix.lower() != ".wav":
        audio = _synthesize_openai_audio(endpoint[0], endpoint[1], clean_text, str(voice or "").strip().lower())
        target.write_bytes(audio)
        engine = "openai-tts"
    else:
        if target.suffix.lower() != ".wav":
            target = target.with_suffix(".wav")
        _synthesize_windows_wav(clean_text, target, str(voice or "").strip())
        engine = "windows-sapi-offline"
    size_kb = max(1, round(target.stat().st_size / 1024))
    return f"ΕΓΙΝΕ: Δημιουργήθηκε αρχείο φωνής ({engine}, {size_kb} KB) στο {ws.relative(target)}."
