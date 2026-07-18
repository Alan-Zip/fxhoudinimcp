"""Authenticated HTTP bridge to Houdini's local ``hwebserver``."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import httpx

from fxhoudinimcp.config import max_request_bytes, max_response_bytes
from fxhoudinimcp.errors import ConnectionError, HoudiniCommandError
from fxhoudinimcp.security import AUTH_HEADER, get_or_create_auth_token, url_host

logger = logging.getLogger(__name__)


def _rpc_body(func_name: str, **kwargs: Any) -> dict[str, str]:
    """Build form data for an hwebserver JSON-encoded RPC call."""
    return {"json": json.dumps([func_name, [], kwargs], separators=(",", ":"))}


class HoudiniBridge:
    """Manage bounded, authenticated communication with local Houdini."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8100,
        timeout: float = 120.0,
        *,
        auth_token: str | None = None,
        request_limit: int | None = None,
        response_limit: int | None = None,
    ):
        if not 1 <= int(port) <= 65535:
            raise ValueError("port must be between 1 and 65535")
        self.base_url = f"http://{url_host(host)}:{int(port)}"
        self.timeout = max(1.0, min(float(timeout), 600.0))
        self.auth_token = auth_token or get_or_create_auth_token()
        self.request_limit = request_limit or max_request_bytes()
        self.response_limit = response_limit or max_response_bytes()
        self._client: httpx.AsyncClient | None = None

    @property
    def _api_url(self) -> str:
        return f"{self.base_url}/api"

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                headers={
                    AUTH_HEADER: self.auth_token,
                    "Accept": "application/json, */*",
                    "User-Agent": "fxhoudinimcp-local-bridge",
                },
                follow_redirects=False,
                trust_env=False,
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            )
        return self._client

    async def _post_rpc(
        self,
        func_name: str,
        *,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> Any:
        body = _rpc_body(func_name, **kwargs)
        payload_size = len(body["json"].encode("utf-8"))
        if payload_size > self.request_limit:
            raise ConnectionError(
                f"Request exceeds the configured {self.request_limit}-byte limit",
                details={"request_bytes": payload_size},
            )

        effective_timeout = (
            self.timeout
            if timeout is None
            else max(1.0, min(float(timeout), 600.0))
        )
        client = await self._get_client()
        request = client.build_request(
            "POST",
            self._api_url,
            data=body,
            timeout=effective_timeout,
        )

        try:
            response = await client.send(
                request,
                stream=True,
                follow_redirects=False,
            )
        except httpx.ConnectError as exc:
            raise ConnectionError(
                f"Cannot connect to Houdini at {self.base_url}. "
                "Is Houdini running with the fxhoudinimcp plugin loaded?",
                details={"url": self.base_url},
            ) from exc
        except httpx.TimeoutException as exc:
            raise ConnectionError(
                f"Request to Houdini timed out after {effective_timeout}s",
                details={"timeout": effective_timeout},
            ) from exc
        except httpx.HTTPError as exc:
            raise ConnectionError("Houdini HTTP transport failed") from exc

        try:
            declared_length = response.headers.get("Content-Length")
            if declared_length is not None:
                try:
                    declared_bytes = int(declared_length)
                except ValueError as exc:
                    raise ConnectionError("Houdini returned an invalid Content-Length") from exc
                if declared_bytes > self.response_limit:
                    raise ConnectionError(
                        "Houdini response exceeds the configured "
                        f"{self.response_limit}-byte limit"
                    )

            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > self.response_limit:
                    raise ConnectionError(
                        f"Houdini response exceeds the configured {self.response_limit}-byte limit"
                    )

            if response.status_code >= 400:
                if response.status_code in {401, 403}:
                    message = "Houdini rejected bridge authentication"
                else:
                    message = f"Houdini returned HTTP {response.status_code}"
                raise ConnectionError(message, details={"status_code": response.status_code})

            try:
                return json.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ConnectionError("Houdini returned an invalid JSON response") from exc
        except httpx.TimeoutException as exc:
            raise ConnectionError(
                f"Request to Houdini timed out after {effective_timeout}s",
                details={"timeout": effective_timeout},
            ) from exc
        except httpx.HTTPError as exc:
            raise ConnectionError("Houdini HTTP transport failed") from exc
        finally:
            await response.aclose()

    async def execute(
        self,
        command: str,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Execute a registered command and return its result data."""
        request_id = str(uuid.uuid4())
        logger.info("Houdini command started: %s [%s]", command, request_id)

        result = await self._post_rpc(
            "mcp.execute",
            command=command,
            params=params or {},
            request_id=request_id,
            timeout=timeout,
        )
        timing = result.get("timing_ms", "") if isinstance(result, dict) else ""
        logger.info("Houdini command finished: %s [%s] (%sms)", command, request_id, timing)

        if isinstance(result, dict) and result.get("status") == "error":
            err = result.get("error", {})
            raise HoudiniCommandError(
                message=err.get("message", "Unknown Houdini error"),
                code=err.get("code", "UNKNOWN"),
                details=err,
            )
        if isinstance(result, dict) and result.get("status") == "success":
            return result.get("data", {})
        return result

    async def health_check(self) -> dict[str, Any]:
        """Check whether the authenticated Houdini endpoint is responsive."""
        result = await self._post_rpc("mcp.health")
        if not isinstance(result, dict):
            raise ConnectionError("Houdini health endpoint returned an invalid response")
        return result

    async def close(self) -> None:
        """Close the HTTP client connection."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
