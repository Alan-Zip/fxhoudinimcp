"""Security boundary tests shared by the client and Houdini plugin."""

from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock

import pytest

from fxhoudinimcp.config import houdini_port
from fxhoudinimcp.security import (
    AUTH_TOKEN_ENV,
    AUTH_TOKEN_FILE_ENV,
    SecurityConfigurationError,
    get_or_create_auth_token,
    normalize_loopback_host,
)

sys.modules.setdefault("hou", MagicMock())
sys.path.insert(
    0,
    os.path.join(os.path.dirname(__file__), "..", "houdini", "scripts", "python"),
)

from fxhoudinimcp_server import config as houdini_config  # noqa: E402
from fxhoudinimcp_server import security as houdini_security  # noqa: E402


class FakeRequest:
    def __init__(
        self,
        token: str | None,
        *,
        client="127.0.0.1:50000",
        method="POST",
        content_length=128,
    ):
        self._token = token
        self._client = client
        self._method = method
        self._content_length = content_length

    def headers(self):
        if self._token is None:
            return {}
        return {houdini_security.AUTH_HEADER.lower(): self._token}

    def clientAddress(self):
        return self._client

    def method(self):
        return self._method

    def contentLength(self):
        return self._content_length


@pytest.fixture
def token_environment(monkeypatch, tmp_path):
    token_file = tmp_path / "auth-token"
    monkeypatch.delenv(AUTH_TOKEN_ENV, raising=False)
    monkeypatch.setenv(AUTH_TOKEN_FILE_ENV, str(token_file))
    monkeypatch.setattr(houdini_config.hou, "getenv", lambda _name: None)
    return token_file


def test_client_and_houdini_share_generated_token(token_environment):
    client_token = get_or_create_auth_token()
    server_token = houdini_security.get_or_create_auth_token()
    assert client_token == server_token
    assert len(client_token) >= 32
    assert token_environment.read_text(encoding="ascii") == client_token


def test_short_explicit_token_is_rejected(monkeypatch):
    monkeypatch.setenv(AUTH_TOKEN_ENV, "too-short")
    with pytest.raises(SecurityConfigurationError):
        get_or_create_auth_token()


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1", "[::1]"])
def test_loopback_hosts_are_accepted(host):
    assert normalize_loopback_host(host)


def test_localhost_is_resolved_without_using_dns():
    assert normalize_loopback_host("localhost") == "127.0.0.1"


@pytest.mark.parametrize("port", ["not-a-port", "0", "65536"])
def test_invalid_houdini_ports_are_rejected(monkeypatch, port):
    monkeypatch.setenv("HOUDINI_PORT", port)
    with pytest.raises(ValueError, match="between 1 and 65535"):
        houdini_port()


@pytest.mark.parametrize("host", ["10.0.0.1", "example.com", "0.0.0.0"])
def test_remote_or_wildcard_hosts_are_rejected(host):
    with pytest.raises(SecurityConfigurationError):
        normalize_loopback_host(host)


def test_valid_authenticated_request(token_environment):
    token = get_or_create_auth_token()
    assert houdini_security.validate_request(FakeRequest(token)) is None


def test_missing_token_is_rejected(token_environment):
    get_or_create_auth_token()
    rejection = houdini_security.validate_request(FakeRequest(None))
    assert rejection and rejection[:2] == (401, "AUTHENTICATION_FAILED")


def test_remote_client_is_rejected_before_auth(token_environment):
    token = get_or_create_auth_token()
    rejection = houdini_security.validate_request(
        FakeRequest(token, client=("192.168.1.20", 50000))
    )
    assert rejection and rejection[:2] == (403, "REMOTE_CLIENT_DENIED")


def test_large_request_is_rejected(token_environment, monkeypatch):
    token = get_or_create_auth_token()
    monkeypatch.setenv("FXHOUDINIMCP_MAX_REQUEST_BYTES", "65536")
    rejection = houdini_security.validate_request(
        FakeRequest(token, content_length=65537)
    )
    assert rejection and rejection[:2] == (413, "REQUEST_TOO_LARGE")


def test_non_post_is_rejected(token_environment):
    token = get_or_create_auth_token()
    rejection = houdini_security.validate_request(FakeRequest(token, method="GET"))
    assert rejection and rejection[:2] == (405, "METHOD_NOT_ALLOWED")


def test_code_execution_is_denied_by_default(token_environment, monkeypatch):
    monkeypatch.delenv("FXHOUDINIMCP_ENABLE_CODE_EXECUTION", raising=False)
    assert houdini_security.command_denial("code.execute_python") is not None
    assert houdini_security.command_denial("nodes.create_node") is None


def test_code_execution_can_be_explicitly_enabled(token_environment, monkeypatch):
    monkeypatch.setenv("FXHOUDINIMCP_ENABLE_CODE_EXECUTION", "1")
    monkeypatch.setattr(
        houdini_config.hou,
        "getenv",
        lambda name: os.environ.get(name),
    )
    assert houdini_security.command_denial("code.execute_python") is None
