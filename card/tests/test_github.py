from __future__ import annotations

import io
import json
import urllib.error
from email.message import Message
from typing import TYPE_CHECKING

import pytest

from card.github import (
    API_URL,
    TIMEOUT,
    USER_AGENT,
    GitHubClient,
    GitHubError,
    array,
    boolean,
    integer,
    lookup,
    string,
)
from card.tests.helpers import FakeTransport

if TYPE_CHECKING:
    from collections.abc import Callable

OK = json.dumps({"data": {"viewer": {"login": "tester"}}}).encode()


def http_error(
    code: int, body: bytes = b"", retry_after: str | None = None
) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(API_URL, code, "Reason", headers, io.BytesIO(body))


def client(transport: FakeTransport, sleeps: list[float]) -> GitHubClient:
    return GitHubClient("secret-token", transport=transport, sleep=sleeps.append)


def test_sends_an_authenticated_graphql_request() -> None:
    transport = FakeTransport(OK)

    data = client(transport, []).query("query { viewer { login } }", login="tester")

    assert data == {"viewer": {"login": "tester"}}
    (request,) = transport.requests
    assert request.full_url == API_URL
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "bearer secret-token"
    assert request.get_header("User-agent") == USER_AGENT
    assert request.get_header("Content-type") == "application/json"
    assert isinstance(request.data, bytes)
    assert json.loads(request.data) == {
        "query": "query { viewer { login } }",
        "variables": {"login": "tester"},
    }
    assert transport.timeouts == [TIMEOUT]


def test_retries_server_errors_with_a_growing_wait() -> None:
    transport = FakeTransport(http_error(502), http_error(504), urllib.error.URLError("reset"), OK)
    sleeps: list[float] = []

    data = client(transport, sleeps).query("query { viewer { login } }")

    assert data == {"viewer": {"login": "tester"}}
    assert sleeps == [5.0, 10.0, 20.0]


def test_retries_timeouts() -> None:
    transport = FakeTransport(TimeoutError("timed out"), OK)
    sleeps: list[float] = []

    client(transport, sleeps).query("query { viewer { login } }")

    assert sleeps == [5.0]


def test_gives_up_after_the_last_attempt() -> None:
    transport = FakeTransport(*(http_error(503) for _ in range(4)))
    sleeps: list[float] = []

    with pytest.raises(GitHubError, match=r"HTTP 503 Reason \(gave up after 4 attempts\)"):
        client(transport, sleeps).query("query { viewer { login } }")
    assert len(transport.requests) == 4
    assert sleeps == [5.0, 10.0, 20.0]


def test_does_not_retry_a_refused_request() -> None:
    transport = FakeTransport(http_error(401, b'{"message":"Bad credentials"}'))
    sleeps: list[float] = []

    with pytest.raises(GitHubError, match=r'HTTP 401 Reason: \{"message":"Bad credentials"\}'):
        client(transport, sleeps).query("query { viewer { login } }")
    assert sleeps == []


def test_waits_as_long_as_a_rate_limit_asks() -> None:
    transport = FakeTransport(
        http_error(403, retry_after="30"), http_error(429, retry_after="999"), OK
    )
    sleeps: list[float] = []

    client(transport, sleeps).query("query { viewer { login } }")

    assert sleeps == [30.0, 120.0]


def test_a_forbidden_request_without_retry_after_is_final() -> None:
    transport = FakeTransport(http_error(403, b"Resource not accessible"))

    with pytest.raises(GitHubError, match="HTTP 403"):
        client(transport, []).query("query { viewer { login } }")


def test_graphql_errors_are_raised() -> None:
    body = {"data": {"user": None}, "errors": [{"message": "Could not resolve to a User"}, "odd"]}
    transport = FakeTransport(json.dumps(body).encode())

    with pytest.raises(GitHubError, match="GitHub API error: Could not resolve to a User; odd"):
        client(transport, []).query("query { user { id } }")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"<html>", "not JSON"),
        (b"[]", "unexpected JSON value"),
        (b'{"data": null}', "without any data"),
    ],
)
def test_malformed_responses(body: bytes, message: str) -> None:
    with pytest.raises(GitHubError, match=message):
        client(FakeTransport(body), []).query("query { viewer { login } }")


def test_needs_a_token() -> None:
    with pytest.raises(ValueError, match="token"):
        GitHubClient("")


def test_response_helpers() -> None:
    data: object = {"user": {"id": "U_1", "count": 3, "fork": False, "nodes": [1]}}

    assert lookup(data, "user", "id") == "U_1"
    assert string(data, "user", "id") == "U_1"
    assert integer(data, "user", "count") == 3
    assert boolean(data, "user", "fork") is False
    assert array(data, "user", "nodes") == [1]


@pytest.mark.parametrize(
    ("read", "keys", "message"),
    [
        (lookup, ("user", "name"), "no user.name"),
        (lookup, ("user", "id", "deeper"), "no user.id.deeper"),
        (integer, ("user", "fork"), "user.fork is not a number"),
        (string, ("user", "count"), "user.count is not a string"),
        (boolean, ("user", "id"), "user.id is not a boolean"),
        (array, ("user", "id"), "user.id is not a list"),
    ],
)
def test_response_helpers_reject_unexpected_shapes(
    read: Callable[..., object], keys: tuple[str, ...], message: str
) -> None:
    data: object = {"user": {"id": "U_1", "count": 3, "fork": False}}

    with pytest.raises(GitHubError, match=message):
        read(data, *keys)


def test_closes_the_error_responses() -> None:
    errors = [http_error(502), http_error(401, b"Bad credentials")]

    with pytest.raises(GitHubError):
        client(FakeTransport(*errors), []).query("query { viewer { login } }")

    assert all(error.fp.closed for error in errors)
