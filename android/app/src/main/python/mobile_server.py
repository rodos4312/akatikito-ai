"""Clean-room embedded Python entrypoint for Akatikito Mobile (Chaquopy).

Starts the autonomous Akatikito AI core on 127.0.0.1:<random-port> inside the
Android app's private filesDir (zero root required) and returns connection JSON
to Kotlin/Flutter.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_LOCK = threading.Lock()
_STARTED: dict | None = None


def start_mobile_engine(base_dir: str) -> str:
    """Start (or reuse) the embedded Akatikito localhost HTTP engine."""
    global _STARTED
    with _LOCK:
        if _STARTED is not None:
            return json.dumps(_STARTED, ensure_ascii=False)
        try:
            root = Path(base_dir).resolve()
            data_dir = root / "data"
            workspace_dir = root / "workspace"
            apps_dir = workspace_dir / "apps"
            data_dir.mkdir(parents=True, exist_ok=True)
            apps_dir.mkdir(parents=True, exist_ok=True)

            os.environ["AKATIKITO_SETTINGS_FILE"] = str(data_dir / "settings.json")
            try:
                import certifi
                os.environ["SSL_CERT_FILE"] = certifi.where()
                os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
            except Exception:
                pass

            from akatikito import app_api

            app_api.APP_ROOT = root
            state = app_api.AppState()
            state.settings.checkpoints = False
            if not state.settings.project:
                state.settings.project = str(workspace_dir)
                state.settings.remember_project(str(workspace_dir))
            try:
                state.settings.save()
            except OSError:
                pass

            url, server = app_api.start_server(state)
            thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
                name="akatikito-mobile-core",
            )
            thread.start()

            _STARTED = {
                "ok": True,
                "url": url,
                "token": server.auth_token,
                "workspace": str(workspace_dir),
                "version": app_api._version(),
            }
            return json.dumps(_STARTED, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)
