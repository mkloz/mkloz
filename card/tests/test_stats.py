from __future__ import annotations

import hashlib
import json
import logging
from typing import TYPE_CHECKING

import pytest

from card.config import COUNTS_FILE, STATS_FILE
from card.stats import (
    RepoCount,
    Stats,
    StatsError,
    collect_stats,
    load_counts,
    load_stats,
    main,
    repo_key,
    save_counts,
    save_stats,
)
from card.tests.helpers import FakeGitHub, FakeRepo

if TYPE_CHECKING:
    from pathlib import Path


def github() -> FakeGitHub:
    return FakeGitHub(
        followers=18,
        repos={
            "me/site": FakeRepo(stars=5, head="s1", commits=[(100, 10), (50, 5), (1, 1)]),
            "me/tool": FakeRepo(stars=2, head="t1", commits=[(30, 0)]),
            "me/secret": FakeRepo(private=True, stars=9, head="x1", commits=[(1000, 0)]),
            "me/fork": FakeRepo(fork=True, stars=1, head="f1", commits=[(9999, 0)]),
            "me/empty": FakeRepo(head=None),
            "team/app": FakeRepo(owned=False, stars=50, head="a1", commits=[(7, 3), (3, 2)]),
        },
    )


def test_collects_public_numbers_by_default() -> None:
    fake = github()

    stats, counts = collect_stats(fake, "me", include_private=False, counts={})

    assert stats == Stats(
        repos=4,
        contributed=5,
        stars=5 + 2 + 1,
        followers=18,
        commits=3 + 1 + 2,
        lines_added=100 + 50 + 1 + 30 + 7 + 3,
        lines_removed=10 + 5 + 1 + 0 + 3 + 2,
    )
    assert sorted(fake.walked()) == ["me/site", "me/tool", "team/app"]
    assert set(counts) == {repo_key("me/site"), repo_key("me/tool"), repo_key("team/app")}
    listings = [variables for operation, variables in fake.calls if operation == "Repositories"]
    assert {variables.get("privacy") for variables in listings} == {"PUBLIC"}


def test_counts_private_repositories_when_asked() -> None:
    fake = github()

    stats, _ = collect_stats(fake, "me", include_private=True, counts={})

    assert (stats.repos, stats.contributed, stats.stars) == (5, 6, 17)
    assert stats.lines_added == 191 + 1000
    listings = [variables for operation, variables in fake.calls if operation == "Repositories"]
    assert all("privacy" not in variables for variables in listings)


def test_reuses_counts_for_repositories_without_new_commits() -> None:
    fake = github()
    cached = {
        repo_key("me/site"): RepoCount(head="s1", commits=1, added=1, removed=1),
        repo_key("me/tool"): RepoCount(head="old", commits=1, added=1, removed=1),
        repo_key("me/deleted"): RepoCount(head="d1", commits=5, added=5, removed=5),
    }

    stats, counts = collect_stats(fake, "me", include_private=False, counts=cached)

    assert sorted(fake.walked()) == ["me/tool", "team/app"]
    assert counts[repo_key("me/site")] == cached[repo_key("me/site")]
    assert counts[repo_key("me/tool")] == RepoCount(head="t1", commits=1, added=30, removed=0)
    assert repo_key("me/deleted") not in counts
    assert stats.commits == 1 + 1 + 2


def test_reads_every_page() -> None:
    fake = github()
    fake.page_size = 1

    stats, _ = collect_stats(fake, "me", include_private=False, counts={})

    assert (stats.repos, stats.contributed, stats.commits) == (4, 5, 6)
    cursors = [variables["cursor"] for operation, variables in fake.calls if operation == "History"]
    assert cursors.count(None) == 3
    assert "2" in cursors


def test_a_repository_deleted_mid_run_counts_nothing() -> None:
    fake = github()
    fake.repos["team/app"].gone = True

    stats, counts = collect_stats(fake, "me", include_private=False, counts={})

    assert stats.commits == 4
    assert counts[repo_key("team/app")] == RepoCount(head="a1", commits=0, added=0, removed=0)


def test_never_logs_repository_names(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    collect_stats(github(), "me", include_private=True, counts={})

    assert "secret" not in caplog.text
    assert "Walked 4 repositories with new commits; 0 unchanged." in caplog.text


def test_repo_key_is_a_sha256_hash() -> None:
    assert repo_key("me/secret") == hashlib.sha256(b"me/secret").hexdigest()


def test_stats_json_round_trip(stats: Stats, tmp_path: Path) -> None:
    path = tmp_path / "stats.json"

    assert save_stats(stats, path) is True
    assert save_stats(stats, path) is False
    assert load_stats(path) == stats
    assert path.read_text(encoding="utf-8") == json.dumps(stats.to_json(), indent=1) + "\n"
    assert list(stats.to_json()) == [
        "repos",
        "contributed",
        "stars",
        "followers",
        "commits",
        "loc_add",
        "loc_del",
    ]
    assert stats.lines_net == 1_679_272


def test_missing_stats_file(tmp_path: Path) -> None:
    assert load_stats(tmp_path / "stats.json") is None


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{", "stats.json is not valid JSON"),
        ("[]", "stats.json: must hold a JSON object"),
        ('{"repos": 1}', "stats.json: 'contributed' must be a whole number"),
    ],
)
def test_invalid_stats_file(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "stats.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(StatsError, match=message):
        load_stats(path)


@pytest.mark.parametrize("value", [-1, True, 1.5, "7", None])
def test_stats_reject_values_that_are_not_counts(stats: Stats, value: object) -> None:
    data: dict[str, object] = {**stats.to_json(), "stars": value}

    with pytest.raises(StatsError, match="'stars'"):
        Stats.from_json(data)


def test_counts_json_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "loc.json"
    counts = {"b" * 64: RepoCount("h2", 2, 20, 2), "a" * 64: RepoCount("h1", 1, 10, 1)}

    assert save_counts(counts, path) is True

    assert load_counts(path) == counts
    assert json.loads(path.read_text(encoding="utf-8"))["a" * 64] == {
        "add": 10,
        "commits": 1,
        "del": 1,
        "head": "h1",
    }
    text = path.read_text(encoding="utf-8")
    assert text.index("a" * 64) < text.index("b" * 64)


def test_counts_cache_problems_mean_recounting(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "loc.json"
    assert load_counts(path) == {}

    path.write_text("not json", encoding="utf-8")
    assert load_counts(path) == {}

    path.write_text(
        json.dumps({"good": {"head": "h", "commits": 1, "add": 2, "del": 3}, "bad": {"head": 1}}),
        encoding="utf-8",
    )
    assert load_counts(path) == {"good": RepoCount("h", 1, 2, 3)}
    assert "Ignoring 1 invalid entries in loc.json." in caplog.text


def test_the_committed_cache_files_are_valid() -> None:
    stats = load_stats(STATS_FILE)
    counts = load_counts(COUNTS_FILE)
    raw = json.loads(COUNTS_FILE.read_text(encoding="utf-8"))

    assert stats is not None
    assert len(counts) == len(raw)
    assert sum(count.commits for count in counts.values()) == stats.commits


def test_main_needs_a_token(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    assert main([]) == 1
    assert "set ACCESS_TOKEN or GITHUB_TOKEN to a GitHub token" in caplog.text


def test_main_fetches_and_saves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    fake = github()
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.delenv("ACCESS_TOKEN", raising=False)
    monkeypatch.setattr("card.stats.GitHubClient", lambda _token: fake)
    monkeypatch.setattr("card.stats.STATS_FILE", tmp_path / "stats.json")
    monkeypatch.setattr("card.stats.COUNTS_FILE", tmp_path / "loc.json")
    caplog.set_level(logging.INFO)

    assert main(["--login", "me"]) == 0

    stats = load_stats(tmp_path / "stats.json")
    assert stats is not None
    assert (stats.repos, stats.commits) == (4, 6)
    assert len(load_counts(tmp_path / "loc.json")) == 3
    assert "Updated the stats" in caplog.text

    fake.calls.clear()
    assert main(["--login", "me"]) == 0
    assert fake.walked() == []
    assert "The stats are unchanged" in caplog.text

    assert main(["--login", "me", "--force-recount"]) == 0
    assert len(fake.walked()) == 3
