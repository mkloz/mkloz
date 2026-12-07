"""Test doubles and small builders shared by the tests."""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from xml.etree.ElementTree import Element, fromstring

if TYPE_CHECKING:
    import urllib.request

SVG = "{http://www.w3.org/2000/svg}"


def make_png(width: int, height: int) -> bytes:
    """Return a black greyscale PNG, built with the standard library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    pixels = b"".join(b"\x00" + bytes(width) for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def parse_svg(text: str) -> Element:
    """Parse SVG made by the card, which is trusted test output."""
    return fromstring(text)  # noqa: S314 - our own output


def text_content(element: Element) -> str:
    """Return all the text inside ``element``, as a browser would show it."""
    return "".join(element.itertext())


class FakeTransport:
    """Answers HTTP requests from a script of responses, recording each request."""

    def __init__(self, *responses: bytes | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[urllib.request.Request] = []
        self.timeouts: list[float] = []

    def __call__(self, request: urllib.request.Request, *, timeout: float) -> bytes:
        self.requests.append(request)
        self.timeouts.append(timeout)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@dataclass
class FakeRepo:
    """A repository as the fake API knows it."""

    owned: bool = True
    fork: bool = False
    private: bool = False
    stars: int = 0
    head: str | None = "a1"
    commits: list[tuple[int, int]] = field(default_factory=list)
    """Lines (added, removed) by each of the user's commits on the default branch."""
    gone: bool = False
    """Listed, but deleted before its history is read."""


@dataclass
class FakeGitHub:
    """Answers the card's GraphQL queries from in-memory repositories, a page at a time."""

    repos: dict[str, FakeRepo]
    followers: int = 0
    page_size: int = 2
    calls: list[tuple[str, dict[str, object]]] = field(default_factory=list)

    def query(self, document: str, /, **variables: object) -> dict[str, object]:
        match = re.match(r"\s*query (\w+)", document)
        assert match is not None, document
        operation = match.group(1)
        self.calls.append((operation, variables))
        if operation == "User":
            return {"user": {"id": "U_1", "followers": {"totalCount": self.followers}}}
        if operation == "Repositories":
            return self._repositories(variables)
        if operation == "History":
            return self._history(variables)
        raise AssertionError(f"unexpected query {operation}")

    def walked(self) -> list[str]:
        """Return the repositories whose history was read, in order."""
        return [
            f"{variables['owner']}/{variables['name']}"
            for operation, variables in self.calls
            if operation == "History" and variables["cursor"] is None
        ]

    def _page(self, items: list[object], cursor: object) -> tuple[list[object], dict[str, object]]:
        start = int(str(cursor)) if cursor is not None else 0
        end = start + self.page_size
        info = {"hasNextPage": end < len(items), "endCursor": str(end)}
        return items[start:end], info

    def _repositories(self, variables: dict[str, object]) -> dict[str, object]:
        affiliations = variables["affiliations"]
        assert isinstance(affiliations, list)
        public_only = variables.get("privacy") == "PUBLIC"
        names = [
            name
            for name, repo in self.repos.items()
            if (repo.owned or len(affiliations) > 1) and not (public_only and repo.private)
        ]
        nodes: list[object] = [
            {
                "nameWithOwner": name,
                "isFork": self.repos[name].fork,
                "stargazerCount": self.repos[name].stars,
                "defaultBranchRef": None
                if self.repos[name].head is None
                else {"target": {"oid": self.repos[name].head}},
            }
            for name in names
        ]
        page, info = self._page(nodes, variables.get("cursor"))
        connection = {"totalCount": len(nodes), "pageInfo": info, "nodes": page}
        return {"user": {"repositories": connection}}

    def _history(self, variables: dict[str, object]) -> dict[str, object]:
        repo = self.repos[f"{variables['owner']}/{variables['name']}"]
        assert variables["author"] == "U_1"
        if repo.gone:
            return {"repository": None}
        nodes: list[object] = [{"additions": a, "deletions": d} for a, d in repo.commits]
        page, info = self._page(nodes, variables.get("cursor"))
        history = {"totalCount": len(nodes), "pageInfo": info, "nodes": page}
        return {"repository": {"defaultBranchRef": {"target": {"history": history}}}}
