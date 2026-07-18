"""Tests for Houdini-side startup lifecycle behavior."""

from __future__ import annotations

# Built-in
import os
import sys
from unittest.mock import MagicMock

# Third-party
import pytest

sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "houdini", "scripts", "python"),
)
sys.modules.setdefault("hou", MagicMock())

from fxhoudinimcp_server import startup  # noqa: E402


@pytest.fixture(autouse=True)
def reset_startup_state(monkeypatch):
    monkeypatch.setattr(startup, "_server_started", False)
    monkeypatch.setattr(startup, "_hwebserver_started", False)
    monkeypatch.setattr(startup, "_port", 8100)


def test_hwebserver_settings_are_loopback_only():
    settings = startup._hwebserver_settings(8123)

    assert settings["PORT"] == 8123
    assert settings["ADDRESS"] == "127.0.0.1"
    assert settings["IPV6"] is False
    assert settings["ALLOWED_HOSTS"] == ["127.0.0.1", "localhost"]
    assert settings["USE_X_FORWARDED_HOST"] is False


@pytest.mark.parametrize("port", [0, 65536])
def test_start_rejects_invalid_ports(port):
    with pytest.raises(ValueError, match="between 1 and 65535"):
        startup.start(port=port)


def test_ensure_running_starts_when_stopped(monkeypatch):
    calls = []
    monkeypatch.setattr(startup, "start", lambda: calls.append("start"))

    startup.ensure_running()

    assert calls == ["start"]


def test_ensure_running_keeps_enabled_server(monkeypatch):
    calls = []
    monkeypatch.setattr(startup, "_server_started", True)
    monkeypatch.setattr(startup, "start", lambda: calls.append("start"))

    startup.ensure_running()

    assert calls == []


def test_start_resumes_existing_hwebserver_without_rebinding(monkeypatch):
    monkeypatch.setattr(startup, "_hwebserver_started", True)

    startup.start()

    assert startup.is_running()
