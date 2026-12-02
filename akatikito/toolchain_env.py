"""Automatic local dev toolchain discovery (JDK, Android SDK, Flutter, Gradle/Pub caches).

Enriches subprocess environments for `run_command` when standard toolchains are
installed in common Windows/user locations (e.g. D:\\DevTools, Android Studio JBR,
Program Files\\Java, %LOCALAPPDATA%\\Android\\Sdk) without overriding explicit env vars.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any


def _first_existing_dir(candidates: list[Path], required_subpath: str) -> Path | None:
    for cand in candidates:
        try:
            if cand.is_dir() and (cand / required_subpath).exists():
                return cand
        except OSError:
            continue
    return None


def _glob_dirs(parent: Path, pattern: str) -> list[Path]:
    if not parent.is_dir():
        return []
    try:
        return sorted((p for p in parent.glob(pattern) if p.is_dir()), reverse=True)
    except OSError:
        return []


def _find_jdk(base_env: dict[str, str], extra_roots: list[Path] | None = None) -> Path | None:
    existing = str(base_env.get("JAVA_HOME") or "").strip()
    java_exe = "bin/java.exe" if os.name == "nt" else "bin/java"
    if existing and (Path(existing) / java_exe).exists():
        return Path(existing)
    candidates: list[Path] = []
    for root in (extra_roots or []):
        candidates.extend(_glob_dirs(root, "jdk*"))
    if os.name == "nt":
        candidates.extend(_glob_dirs(Path("D:/DevTools"), "jdk*"))
        candidates.append(Path("C:/Program Files/Android/Android Studio/jbr"))
        for base in (
            Path("C:/Program Files/Java"),
            Path("C:/Program Files/Eclipse Adoptium"),
            Path("C:/Program Files/Microsoft"),
        ):
            candidates.extend(_glob_dirs(base, "jdk*"))
    return _first_existing_dir(candidates, java_exe)


def _find_android_sdk(base_env: dict[str, str], extra_roots: list[Path] | None = None) -> Path | None:
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = str(base_env.get(var) or "").strip()
        if val and Path(val).is_dir():
            return Path(val)
    candidates: list[Path] = []
    for root in (extra_roots or []):
        candidates.append(root / "android-sdk")
    if os.name == "nt":
        candidates.append(Path("D:/DevTools/android-sdk"))
        local_app = str(base_env.get("LOCALAPPDATA") or "").strip()
        if local_app:
            candidates.append(Path(local_app) / "Android" / "Sdk")
        candidates.append(Path("C:/Android/Sdk"))
    return _first_existing_dir(candidates, "platform-tools")


def _safe_home() -> Path | None:
    try:
        return Path.home()
    except (OSError, RuntimeError):
        return None


def _find_flutter(extra_roots: list[Path] | None = None) -> Path | None:
    exe = "bin/flutter.bat" if os.name == "nt" else "bin/flutter"
    candidates: list[Path] = []
    for root in (extra_roots or []):
        candidates.append(root / "flutter")
    if os.name == "nt":
        candidates.extend([
            Path("D:/DevTools/flutter"),
            Path("C:/src/flutter"),
            Path("C:/flutter"),
        ])
        home = _safe_home()
        if home is not None:
            candidates.append(home / "flutter")
    return _first_existing_dir(candidates, exe)


def discover_toolchains(base_env: dict[str, str] | None = None, extra_roots: list[Path] | None = None) -> dict[str, str]:
    """Return discovered env vars & extra PATH entries (without mutating os.environ)."""
    env = dict(os.environ if base_env is None else base_env)
    updates: dict[str, str] = {}
    path_additions: list[str] = []

    jdk = _find_jdk(env, extra_roots)
    if jdk is not None:
        updates.setdefault("JAVA_HOME", str(jdk))
        path_additions.append(str(jdk / "bin"))

    sdk = _find_android_sdk(env, extra_roots)
    if sdk is not None:
        updates.setdefault("ANDROID_HOME", str(sdk))
        updates.setdefault("ANDROID_SDK_ROOT", str(sdk))
        pt = sdk / "platform-tools"
        if pt.is_dir():
            path_additions.append(str(pt))

    flutter = _find_flutter(extra_roots)
    if flutter is not None:
        path_additions.append(str(flutter / "bin"))

    if os.name == "nt":
        for var, folder in (
            ("GRADLE_USER_HOME", Path("D:/DevTools/gradle-cache")),
            ("PUB_CACHE", Path("D:/DevTools/pub-cache")),
        ):
            if not env.get(var) and folder.is_dir():
                updates[var] = str(folder)

    if path_additions:
        existing_path = env.get("PATH") or env.get("Path") or ""
        existing_lower = {p.strip().casefold() for p in existing_path.split(os.pathsep) if p.strip()}
        fresh = [p for p in path_additions if p.casefold() not in existing_lower]
        if fresh:
            updates["PATH"] = os.pathsep.join(fresh + ([existing_path] if existing_path else []))
    return updates


@lru_cache(maxsize=1)
def _cached_discover() -> dict[str, str]:
    return discover_toolchains()


def build_command_env(ws: Any = None) -> dict[str, str]:
    """Build enriched subprocess environment for run_command with discovered toolchains."""
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUTF8", "1")
    env.update(_cached_discover())
    ws_env = getattr(ws, "command_env", None) if ws is not None else None
    if isinstance(ws_env, dict):
        for k, v in ws_env.items():
            if isinstance(k, str) and v is not None:
                env[k] = str(v)
    return env
