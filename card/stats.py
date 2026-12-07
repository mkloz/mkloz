"""Fetch the GitHub numbers on the card into ``card/cache/stats.json``.

Usage, from the repository root::

    GITHUB_TOKEN=... python -m card.stats [--login NAME] [--force-recount] [-v]

Environment:
    ACCESS_TOKEN   Optional token that can read your private repositories. Only
                   needed when profile.toml sets ``include_private = true``.
    GITHUB_TOKEN   Used when ACCESS_TOKEN is empty, such as the workflow's own token.

Repositories, stars and followers come straight from GitHub's GraphQL API.
Commits and lines of code come from walking the default branch of every
repository you own or contribute to (forks aside) and adding up your own
commits. A repository is only walked again when its latest commit changes:
``card/cache/loc.json`` keeps the counts, keyed by a SHA-256 hash of each
repository's name so private names never appear in this public repository.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Final, Self

from card import github
from card.cli import configure_logging, parser, run
from card.config import COUNTS_FILE, PROFILE_FILE, STATS_FILE
from card.content import load_profile
from card.errors import CardError
from card.files import write_text_atomic
from card.github import GitHubClient

if TYPE_CHECKING:
    import argparse
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from card.github import GraphQL

TOKEN_VARIABLES: Final = ("ACCESS_TOKEN", "GITHUB_TOKEN")
OWNED: Final = ("OWNER",)
AFFILIATED: Final = ("OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER")

USER_QUERY: Final = """
query User($login: String!) {
  user(login: $login) { id followers { totalCount } }
}"""

REPOSITORIES_QUERY: Final = """
query Repositories(
  $login: String!, $affiliations: [RepositoryAffiliation], $privacy: RepositoryPrivacy,
  $cursor: String
) {
  user(login: $login) {
    repositories(
      first: 100, after: $cursor, ownerAffiliations: $affiliations, privacy: $privacy
    ) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { nameWithOwner isFork stargazerCount defaultBranchRef { target { oid } } }
    }
  }
}"""

HISTORY_QUERY: Final = """
query History($owner: String!, $name: String!, $author: ID!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 100, after: $cursor, author: {id: $author}) {
            totalCount
            pageInfo { hasNextPage endCursor }
            nodes { additions deletions }
          }
        }
      }
    }
  }
}"""

logger = logging.getLogger(__name__)


class StatsError(CardError):
    """``stats.json`` holds something other than the numbers this tool writes."""


@dataclass(frozen=True, slots=True)
class Stats:
    """The GitHub numbers shown on the card."""

    repos: int
    """Repositories you own."""
    contributed: int
    """Repositories you own, collaborate on, or reach through an organisation."""
    stars: int
    """Stars on the repositories you own."""
    followers: int
    commits: int
    """Your commits on the default branches of the contributed repositories."""
    lines_added: int
    lines_removed: int

    @property
    def lines_net(self) -> int:
        """Lines added minus lines removed."""
        return self.lines_added - self.lines_removed

    def to_json(self) -> dict[str, int]:
        """Return the numbers as stored in ``stats.json``."""
        return {
            "repos": self.repos,
            "contributed": self.contributed,
            "stars": self.stars,
            "followers": self.followers,
            "commits": self.commits,
            "loc_add": self.lines_added,
            "loc_del": self.lines_removed,
        }

    @classmethod
    def from_json(cls, data: object) -> Self:
        """Read numbers stored by :meth:`to_json`.

        Raises:
            StatsError: A number is missing, negative or not a whole number.
        """
        if not isinstance(data, dict):
            raise StatsError("must hold a JSON object")

        def count(key: str) -> int:
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise StatsError(f"'{key}' must be a whole number of at least 0")
            return value

        return cls(
            repos=count("repos"),
            contributed=count("contributed"),
            stars=count("stars"),
            followers=count("followers"),
            commits=count("commits"),
            lines_added=count("loc_add"),
            lines_removed=count("loc_del"),
        )


@dataclass(frozen=True, slots=True)
class RepoCount:
    """Your commits and their changed lines in one repository, up to commit ``head``."""

    head: str
    commits: int
    added: int
    removed: int

    def to_json(self) -> dict[str, str | int]:
        """Return the counts as stored in ``loc.json``."""
        return {"head": self.head, "commits": self.commits, "add": self.added, "del": self.removed}

    @classmethod
    def from_json(cls, data: object) -> Self | None:
        """Read counts stored by :meth:`to_json`; ``None`` if they are not valid."""
        match data:
            case {
                "head": str(head),
                "commits": int(commits),
                "add": int(added),
                "del": int(removed),
            } if min(commits, added, removed) >= 0:
                return cls(head, commits, added, removed)
            case _:
                return None


@dataclass(frozen=True, slots=True)
class Repository:
    """A repository as listed by the GraphQL API."""

    name_with_owner: str
    is_fork: bool
    stars: int
    head: str | None
    """Latest commit on the default branch; ``None`` for an empty repository."""


def repo_key(name_with_owner: str) -> str:
    """Return the cache key for a repository: a SHA-256 hash, so names stay private."""
    return hashlib.sha256(name_with_owner.encode()).hexdigest()


def collect_stats(
    client: GraphQL,
    login: str,
    *,
    include_private: bool,
    counts: Mapping[str, RepoCount],
) -> tuple[Stats, dict[str, RepoCount]]:
    """Fetch the numbers for ``login``.

    Args:
        client: Runs the GraphQL queries.
        login: GitHub user name.
        include_private: Count private repositories too, as far as the token can see them.
        counts: Commit counts from an earlier run, by :func:`repo_key`. A repository
            whose latest commit has not changed is not walked again.

    Returns:
        The numbers, and the commit counts to keep for the next run.
    """
    user = client.query(USER_QUERY, login=login)
    author_id = github.string(user, "user", "id")
    owned_total, owned = _repositories(client, login, OWNED, include_private=include_private)
    contributed_total, contributed = _repositories(
        client, login, AFFILIATED, include_private=include_private
    )

    kept: dict[str, RepoCount] = {}
    walked = 0
    for repo in contributed:
        # Forks are skipped: walking an upstream's whole history is slow and rarely yours.
        if repo.is_fork or repo.head is None:
            continue
        key = repo_key(repo.name_with_owner)
        count = counts.get(key)
        if count is None or count.head != repo.head:
            count = _count_commits(client, repo.name_with_owner, repo.head, author_id)
            walked += 1
        kept[key] = count
    # Repository names are left out of the log on purpose: it is public, and some may be private.
    logger.info(
        "Walked %d repositories with new commits; %d unchanged.", walked, len(kept) - walked
    )

    stats = Stats(
        repos=owned_total,
        contributed=contributed_total,
        stars=sum(repo.stars for repo in owned),
        followers=github.integer(user, "user", "followers", "totalCount"),
        commits=sum(count.commits for count in kept.values()),
        lines_added=sum(count.added for count in kept.values()),
        lines_removed=sum(count.removed for count in kept.values()),
    )
    return stats, kept


def _repositories(
    client: GraphQL, login: str, affiliations: Sequence[str], *, include_private: bool
) -> tuple[int, list[Repository]]:
    """Return the total count and every repository with one of ``affiliations``."""
    variables: dict[str, object] = {"login": login, "affiliations": list(affiliations)}
    if not include_private:
        variables["privacy"] = "PUBLIC"
    repositories: list[Repository] = []
    cursor: str | None = None
    while True:
        data = client.query(REPOSITORIES_QUERY, **variables, cursor=cursor)
        page = github.lookup(data, "user", "repositories")
        repositories += (_repository(node) for node in github.array(page, "nodes"))
        if not github.boolean(page, "pageInfo", "hasNextPage"):
            return github.integer(page, "totalCount"), repositories
        cursor = github.string(page, "pageInfo", "endCursor")


def _repository(node: object) -> Repository:
    branch = github.lookup(node, "defaultBranchRef")
    return Repository(
        name_with_owner=github.string(node, "nameWithOwner"),
        is_fork=github.boolean(node, "isFork"),
        stars=github.integer(node, "stargazerCount"),
        head=None if branch is None else github.string(branch, "target", "oid"),
    )


def _count_commits(client: GraphQL, name_with_owner: str, head: str, author_id: str) -> RepoCount:
    """Count your commits on a repository's default branch, and the lines they changed."""
    owner, name = name_with_owner.split("/", 1)
    commits = added = removed = 0
    cursor: str | None = None
    while True:
        data = client.query(HISTORY_QUERY, owner=owner, name=name, author=author_id, cursor=cursor)
        repository = github.lookup(data, "repository")
        branch = None if repository is None else github.lookup(repository, "defaultBranchRef")
        if branch is None:  # gone or emptied since it was listed
            break
        history = github.lookup(branch, "target", "history")
        commits = github.integer(history, "totalCount")
        for node in github.array(history, "nodes"):
            added += github.integer(node, "additions")
            removed += github.integer(node, "deletions")
        if not github.boolean(history, "pageInfo", "hasNextPage"):
            break
        cursor = github.string(history, "pageInfo", "endCursor")
    return RepoCount(head=head, commits=commits, added=added, removed=removed)


def load_stats(path: Path = STATS_FILE) -> Stats | None:
    """Read ``stats.json``; ``None`` if the stats have not been fetched yet.

    Raises:
        StatsError: The file is not valid JSON or does not hold valid stats.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return Stats.from_json(json.loads(text))
    except ValueError as error:
        raise StatsError(f"{path.name} is not valid JSON: {error}") from error
    except StatsError as error:
        raise StatsError(f"{path.name}: {error}") from error


def save_stats(stats: Stats, path: Path = STATS_FILE) -> bool:
    """Write ``stats.json``; return whether the numbers changed."""
    return write_text_atomic(path, json.dumps(stats.to_json(), indent=1) + "\n")


def load_counts(path: Path = COUNTS_FILE) -> dict[str, RepoCount]:
    """Read the commit counts kept from earlier runs.

    The counts are only a cache: a missing or unreadable file, or an invalid
    entry, just means those repositories are walked again.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        logger.warning("%s is not valid JSON; counting every repository again.", path.name)
        return {}
    if not isinstance(data, dict):
        logger.warning("%s is not a JSON object; counting every repository again.", path.name)
        return {}
    counts = {key: count for key, value in data.items() if (count := RepoCount.from_json(value))}
    if len(counts) < len(data):
        logger.warning("Ignoring %d invalid entries in %s.", len(data) - len(counts), path.name)
    return counts


def save_counts(counts: Mapping[str, RepoCount], path: Path = COUNTS_FILE) -> bool:
    """Write the commit counts for the next run; return whether they changed."""
    data = {key: count.to_json() for key, count in counts.items()}
    return write_text_atomic(path, json.dumps(data, indent=1, sort_keys=True) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool; return the exit status."""
    arguments = parser("card.stats", "Fetch the GitHub numbers for the profile card.")
    arguments.add_argument(
        "--login", help="GitHub user name (default: github_login in profile.toml)"
    )
    arguments.add_argument(
        "--force-recount",
        action="store_true",
        help="ignore the cached commit counts and walk every repository again",
    )
    args = arguments.parse_args(argv)
    configure_logging(verbose=args.verbose)
    return run(partial(_update, args))


def _update(args: argparse.Namespace) -> None:
    profile = load_profile(PROFILE_FILE)
    login: str = args.login or profile.github_login
    previous = {} if args.force_recount else load_counts(COUNTS_FILE)
    stats, counts = collect_stats(
        GitHubClient(_token()), login, include_private=profile.include_private, counts=previous
    )
    save_counts(counts, COUNTS_FILE)
    changed = save_stats(stats, STATS_FILE)
    summary = json.dumps(stats.to_json())
    logger.info("%s: %s", "Updated the stats" if changed else "The stats are unchanged", summary)


def _token() -> str:
    """Return the first GitHub token set in the environment."""
    for name in TOKEN_VARIABLES:
        if token := os.environ.get(name):
            return token
    raise CardError(f"set {' or '.join(TOKEN_VARIABLES)} to a GitHub token")


if __name__ == "__main__":
    raise SystemExit(main())
