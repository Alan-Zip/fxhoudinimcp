"""Tests for the bounded authenticated HTTP bridge."""

from __future__ import annotations

import json

import httpx
import pytest
import pytest_asyncio

from fxhoudinimcp.bridge import HoudiniBridge
from fxhoudinimcp.errors import ConnectionError, HoudiniCommandError
from fxhoudinimcp.security import AUTH_HEADER, SecurityConfigurationError

_TOKEN = "t" * 48


def _attach_transport(bridge: HoudiniBridge, handler) -> None:
    bridge._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers={AUTH_HEADER: bridge.auth_token},
        trust_env=False,
    )


@pytest_asyncio.fixture
async def bridge():
    instance = HoudiniBridge(auth_token=_TOKEN)
    yield instance
    await instance.close()


class TestHoudiniBridgeInit:
    def test_default_url(self):
        bridge = HoudiniBridge(auth_token=_TOKEN)
        assert bridge.base_url == "http://127.0.0.1:8100"
        assert bridge._api_url == "http://127.0.0.1:8100/api"

    def test_ipv6_loopback_url(self):
        bridge = HoudiniBridge(host="::1", port=9090, auth_token=_TOKEN)
        assert bridge.base_url == "http://[::1]:9090"

    def test_remote_host_is_rejected(self):
        with pytest.raises(SecurityConfigurationError):
            HoudiniBridge(host="10.0.0.1", auth_token=_TOKEN)

    def test_invalid_port_is_rejected(self):
        with pytest.raises(ValueError):
            HoudiniBridge(port=0, auth_token=_TOKEN)


class TestExecute:
    @pytest.mark.asyncio
    async def test_success_and_auth_header(self, bridge):
        async def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers[AUTH_HEADER] == _TOKEN
            body = (await request.aread()).decode()
            assert "mcp.execute" in body
            return httpx.Response(
                200,
                json={"status": "success", "data": {"key": "val"}, "timing_ms": 5.0},
            )

        _attach_transport(bridge, handler)
        assert await bridge.execute("scene.get_info") == {"key": "val"}

    @pytest.mark.asyncio
    async def test_houdini_error_raises_command_error(self, bridge):
        async def handler(_request):
            return httpx.Response(
                200,
                json={
                    "status": "error",
                    "error": {"code": "NODE_NOT_FOUND", "message": "Node not found: /bad"},
                },
            )

        _attach_transport(bridge, handler)
        with pytest.raises(HoudiniCommandError) as exc_info:
            await bridge.execute("nodes.get_info", {"path": "/bad"})
        assert exc_info.value.code == "NODE_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_connect_error(self, bridge):
        async def handler(request):
            raise httpx.ConnectError("refused", request=request)

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="Cannot connect"):
            await bridge.execute("scene.get_info")

    @pytest.mark.asyncio
    async def test_timeout_error(self, bridge):
        async def handler(request):
            raise httpx.ReadTimeout("timeout", request=request)

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="timed out"):
            await bridge.execute("scene.get_info")

    @pytest.mark.asyncio
    async def test_auth_status_is_sanitized(self, bridge):
        async def handler(_request):
            return httpx.Response(401, json={"error": "do not reflect this"})

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="authentication") as exc_info:
            await bridge.execute("scene.get_info")
        assert "do not reflect" not in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_raw_result_fallback(self, bridge):
        async def handler(_request):
            return httpx.Response(200, json={"directly": "returned"})

        _attach_transport(bridge, handler)
        assert await bridge.execute("some.command") == {"directly": "returned"}

    @pytest.mark.asyncio
    async def test_invalid_json_is_rejected(self, bridge):
        async def handler(_request):
            return httpx.Response(200, content=b"not-json")

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="invalid JSON"):
            await bridge.execute("some.command")

    @pytest.mark.asyncio
    async def test_response_limit(self):
        bridge = HoudiniBridge(auth_token=_TOKEN, response_limit=64)

        async def handler(_request):
            return httpx.Response(200, content=b"x" * 65)

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="response exceeds"):
            await bridge.execute("some.command")
        await bridge.close()

    @pytest.mark.asyncio
    async def test_request_limit(self):
        bridge = HoudiniBridge(auth_token=_TOKEN, request_limit=64)
        with pytest.raises(ConnectionError, match="Request exceeds"):
            await bridge.execute("some.command", {"payload": "x" * 100})
        await bridge.close()


class TestHealthCheck:
    @pytest.mark.asyncio
    async def test_success(self, bridge):
        async def handler(_request):
            return httpx.Response(200, json={"status": "ok", "houdini_version": "22.0.368"})

        _attach_transport(bridge, handler)
        result = await bridge.health_check()
        assert result["houdini_version"] == "22.0.368"

    @pytest.mark.asyncio
    async def test_non_object_response_is_rejected(self, bridge):
        async def handler(_request):
            return httpx.Response(200, content=json.dumps(["ok"]).encode())

        _attach_transport(bridge, handler)
        with pytest.raises(ConnectionError, match="invalid response"):
            await bridge.health_check()


class TestClose:
    @pytest.mark.asyncio
    async def test_close_with_client(self):
        bridge = HoudiniBridge(auth_token=_TOKEN)
        client = httpx.AsyncClient()
        bridge._client = client
        await bridge.close()
        assert client.is_closed
        assert bridge._client is None

    @pytest.mark.asyncio
    async def test_close_without_client(self):
        bridge = HoudiniBridge(auth_token=_TOKEN)
        await bridge.close()
