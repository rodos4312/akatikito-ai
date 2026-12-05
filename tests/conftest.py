"""Local tests must never reach a billable provider or another external service."""
import ipaddress
import os
import socket
import sys

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: >2s, heavy I/O, large corpus, or browser tests")
    config.addinivalue_line("markers", "windows: tests that require Windows OS")
    config.addinivalue_line("markers", "linux: tests that require Linux OS")


def pytest_runtest_setup(item):
    if item.get_closest_marker("windows") and os.name != "nt":
        pytest.skip("Windows-only test")
    if item.get_closest_marker("linux") and not sys.platform.startswith("linux"):
        pytest.skip("Linux-only test")


@pytest.fixture(autouse=True)
def local_network_only(monkeypatch):
    connect,connect_ex=socket.socket.connect,socket.socket.connect_ex

    def check(address):
        if isinstance(address,tuple):
            host=str(address[0])
            if host.casefold()=="localhost":
                return
            try:
                if ipaddress.ip_address(host).is_loopback:
                    return
            except ValueError:
                pass
            raise RuntimeError("External network disabled in local tests; use a scripted model or loopback fixture.")

    def guarded(self,address):
        check(address)
        return connect(self,address)

    def guarded_ex(self,address):
        check(address)
        return connect_ex(self,address)

    monkeypatch.setattr(socket.socket,"connect",guarded)
    monkeypatch.setattr(socket.socket,"connect_ex",guarded_ex)


@pytest.fixture(autouse=True)
def isolate_app_data(monkeypatch, tmp_path_factory):
    """Ensure tests NEVER read or write the owner's real data/ directory."""
    from akatikito import agenda as agenda_mod
    from akatikito import doctor as doctor_mod
    from akatikito import memory as memory_mod
    from akatikito import settings as settings_mod

    data_dir = tmp_path_factory.mktemp("akatikito_data")
    mem_dir = data_dir / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    updates_dir = data_dir / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)

    settings_file = data_dir / "settings.json"
    agenda_file = data_dir / "agenda.json"

    monkeypatch.setenv("AKATIKITO_SETTINGS_FILE", str(settings_file))
    monkeypatch.setenv("AKATIKITO_MEMORY_DIR", str(mem_dir))
    monkeypatch.setenv("AKATIKITO_TEMP_DIR", str(updates_dir))
    monkeypatch.setattr(settings_mod, "DEFAULT_PATH", settings_file)
    monkeypatch.setattr(doctor_mod, "DEFAULT_PATH", settings_file)
    monkeypatch.setattr(agenda_mod, "DEFAULT_PATH", agenda_file)
    monkeypatch.setattr(memory_mod, "DIR", mem_dir)


@pytest.fixture(autouse=True)
def no_unrecoverable_commands(monkeypatch):
    """Hard safety net: tests must never execute hardline destructive shell commands."""
    import functools
    import subprocess
    from akatikito.command_danger import is_hardline_dangerous

    orig_popen = subprocess.Popen
    orig_run = subprocess.run

    def _guard_cmd(args):
        cmd_str = " ".join(str(x) for x in args) if isinstance(args, (list, tuple)) else str(args or "")
        reason = is_hardline_dangerous(cmd_str)
        if reason:
            raise RuntimeError(f"Blocked unrecoverable test command: {reason}")

    @functools.wraps(orig_popen)
    def guarded_popen(args, *a, **kw):
        _guard_cmd(args)
        return orig_popen(args, *a, **kw)

    @functools.wraps(orig_run)
    def guarded_run(args, *a, **kw):
        _guard_cmd(args)
        return orig_run(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", guarded_popen)
    monkeypatch.setattr(subprocess, "run", guarded_run)
