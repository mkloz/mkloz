"""A small GitHub GraphQL client that retries GitHub's transient failures."""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING, Final, Protocol

from card.errors import CardError

if TYPE_CHECKING:
    from collections.abc import Callable
    from email.message import Message

API_URL: Final = "https://api.github.com/graphql"
USER_AGENT: Final = "mkloz-profile-card"
"""GitHub rejects API requests without a User-Agent."""

TIMEOUT: Final = 60.0
"""Seconds to wait for one response; long commit histories can be slow."""
ATTEMPTS: Final = 4
BACKOFF: Final = 5.0
"""Seconds to wait before the first retry; the wait doubles after each failure."""
MAX_RETRY_AFTER: Final = 120.0
"""Longest wait honoured from a ``Retry-After`` header, in seconds."""

_RETRY_STATUSES: Final = frozenset({429, 500, 502, 503, 504})
_FORBIDDEN: Final = 403
_ERROR_BODY_LIMIT: Final = 300

logger = logging.getLogger(__name__)


class GitHubError(CardError):
    """The GitHub API could not be reached, refused a request, or answered with an error."""


class GraphQL(Protocol):
    """Anything that runs a GraphQL query and returns its ``data``."""

    def query(self, document: str, /, **variables: object) -> dict[str, object]:
        """Run the GraphQL ``document`` with ``variables`` and return the response's data."""


class Transport(Protocol):
    """Sends one HTTP request and returns the response body.

    Failures are raised as :mod:`urllib.error` exceptions, as by
    :func:`urllib.request.urlopen`.
    """

    def __call__(self, request: urllib.request.Request, *, timeout: float) -> bytes:
        """Send ``request``, waiting at most ``timeout`` seconds for the answer."""


def urlopen_transport(request: urllib.request.Request, *, timeout: float) -> bytes:
    """Send ``request`` with :func:`urllib.request.urlopen`."""
    # The URL is always API_URL, a fixed https address.
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        body: bytes = response.read()
    return body


class GitHubClient:
    """Runs queries against GitHub's GraphQL API.

    Requests that fail for reasons GitHub documents as temporary (timeouts,
    server errors, rate limits with a ``Retry-After``) are retried with an
    exponential backoff before giving up.
    """

    def __init__(
        self,
        token: str,
        *,
        transport: Transport = urlopen_transport,
        sleep: Callable[[float], None] = time.sleep,
        attempts: int = ATTEMPTS,
        backoff: float = BACKOFF,
    ) -> None:
        if not token:
            raise ValueError("a GitHub token is required")
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self._headers = {
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        self._transport = transport
        self._sleep = sleep
        self._attempts = attempts
        self._backoff = backoff

    def query(self, document: str, /, **variables: object) -> dict[str, object]:
        """Run ``document`` with ``variables`` and return the response's ``data``.

        Raises:
            GitHubError: The request failed for good, or GitHub reported errors.
        """
        payload = json.dumps({"query": document, "variables": variables}).encode()
        for attempt in range(1, self._attempts + 1):
            try:
                return _data(self._send(payload))
            except _TemporaryError as problem:
                if attempt == self._attempts:
                    raise GitHubError(f"{problem} (gave up after {attempt} attempts)") from problem
                delay = problem.retry_after or self._backoff * 2 ** (attempt - 1)
                logger.warning(
                    "GitHub API: %s; retrying in %.0f s (attempt %d of %d)",
                    problem,
                    delay,
                    attempt + 1,
                    self._attempts,
                )
                self._sleep(delay)
        raise AssertionError("unreachable: the last attempt returns or raises")

    def _send(self, payload: bytes) -> bytes:
        request = urllib.request.Request(
            API_URL, data=payload, headers=self._headers, method="POST"
        )
        try:
            return self._transport(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            with error:  # an HTTP error holds the response open until it is closed
                retry_after = _retry_after(error.headers)
                reason = f"HTTP {error.code} {error.reason}"
                if error.code in _RETRY_STATUSES or (
                    error.code == _FORBIDDEN and retry_after is not None
                ):
                    raise _TemporaryError(reason, retry_after) from error
                raise GitHubError(
                    f"GitHub API refused the request: {reason}{_body(error)}"
                ) from error
        except (OSError, http.client.HTTPException) as error:
            # URLError (no connection), TimeoutError and dropped connections.
            raise _TemporaryError(f"no response ({error})") from error


class _TemporaryError(Exception):
    """A failure worth retrying, optionally with how long GitHub asked us to wait."""

    def __init__(self, reason: str, retry_after: float | None = None) -> None:
        super().__init__(reason)
        self.retry_after = retry_after


def _data(body: bytes) -> dict[str, object]:
    """Return the ``data`` of a GraphQL response, raising its errors if it has any."""
    try:
        response = json.loads(body)
    except ValueError as error:
        raise GitHubError("GitHub API answered with something that is not JSON") from error
    if not isinstance(response, dict):
        raise GitHubError("GitHub API answered with an unexpected JSON value")
    if errors := response.get("errors"):
        messages = (
            str(error.get("message", error)) if isinstance(error, dict) else str(error)
            for error in (errors if isinstance(errors, list) else [errors])
        )
        raise GitHubError(f"GitHub API error: {'; '.join(messages)}")
    data = response.get("data")
    if not isinstance(data, dict):
        raise GitHubError("GitHub API answered without any data")
    return data


def _retry_after(headers: Message | None) -> float | None:
    """Return the wait a ``Retry-After`` header asks for, if it gives one in seconds."""
    value = headers.get("Retry-After") if headers is not None else None
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None  # an HTTP date: fall back to the usual backoff
    return None if seconds is None else min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _body(error: urllib.error.HTTPError) -> str:
    """Return the start of an error response's body, which says what went wrong."""
    try:
        text = error.read(_ERROR_BODY_LIMIT).decode("utf-8", "replace").strip()
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    return f": {text}" if text else ""


def lookup(data: object, *keys: str) -> object:
    """Return the value at ``keys`` in a GraphQL response's nested objects.

    Raises:
        GitHubError: The response does not have that shape.
    """
    for depth, key in enumerate(keys):
        if not isinstance(data, dict) or key not in data:
            where = ".".join(keys[: depth + 1])
            raise GitHubError(f"unexpected response from GitHub: no {where}")
        data = data[key]
    return data


def integer(data: object, *keys: str) -> int:
    """Return the whole number at ``keys``; see :func:`lookup`."""
    value = lookup(data, *keys)
    if isinstance(value, bool) or not isinstance(value, int):
        raise GitHubError(f"unexpected response from GitHub: {'.'.join(keys)} is not a number")
    return value


def string(data: object, *keys: str) -> str:
    """Return the string at ``keys``; see :func:`lookup`."""
    value = lookup(data, *keys)
    if not isinstance(value, str):
        raise GitHubError(f"unexpected response from GitHub: {'.'.join(keys)} is not a string")
    return value


def boolean(data: object, *keys: str) -> bool:
    """Return the true-or-false value at ``keys``; see :func:`lookup`."""
    value = lookup(data, *keys)
    if not isinstance(value, bool):
        raise GitHubError(f"unexpected response from GitHub: {'.'.join(keys)} is not a boolean")
    return value


def array(data: object, *keys: str) -> list[object]:
    """Return the list at ``keys``; see :func:`lookup`."""
    value = lookup(data, *keys)
    if not isinstance(value, list):
        raise GitHubError(f"unexpected response from GitHub: {'.'.join(keys)} is not a list")
    return value
