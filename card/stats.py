#!/usr/bin/env python3
"""Fetch the live numbers for the profile card into card/cache/stats.json.

Environment:
  ACCESS_TOKEN   optional fine-grained token; only needed to count private repos
  GITHUB_TOKEN   the workflow's built-in token, used when ACCESS_TOKEN is empty
  USER_NAME      GitHub login (defaults to github_login in profile.toml)
  FORCE_RECOUNT  set to 1 to ignore the lines-of-code cache and recount everything

Lines of code and commits come from walking each repo's default branch and adding
up your own commits. A repo is only re-walked when its latest commit changes; the
cache stores hashed repo names so private repo names never appear in this public repo.
Standard library only. Needs Python 3.11+ (tomllib).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

CARD = Path(__file__).resolve().parent
CACHE = CARD / "cache"
API = "https://api.github.com/graphql"


def gql(query: str, **variables) -> dict:
    token = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("stats.py: set ACCESS_TOKEN or GITHUB_TOKEN")
    body = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(API, data=body, headers={
        "Authorization": f"bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "profile-card",
    })
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            # GitHub occasionally times out on long histories; try again before giving up.
            if error.code in (502, 503, 504) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        if payload.get("errors"):
            raise RuntimeError(payload["errors"])
        return payload["data"]
    raise RuntimeError("unreachable")


def repositories(login: str, affiliations: str, public_only: bool) -> tuple[int, list[dict]]:
    privacy = ", privacy: PUBLIC" if public_only else ""
    query = f"""
    query($login: String!, $cursor: String) {{
      user(login: $login) {{
        repositories(first: 100, after: $cursor, ownerAffiliations: {affiliations}{privacy}) {{
          totalCount
          pageInfo {{ hasNextPage endCursor }}
          nodes {{ nameWithOwner isFork stargazerCount defaultBranchRef {{ target {{ oid }} }} }}
        }}
      }}
    }}"""
    nodes: list[dict] = []
    cursor = None
    while True:
        page = gql(query, login=login, cursor=cursor)["user"]["repositories"]
        nodes += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return page["totalCount"], nodes
        cursor = page["pageInfo"]["endCursor"]


HISTORY = """
query($owner: String!, $name: String!, $author: ID!, $cursor: String) {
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


def count_repo(name_with_owner: str, author_id: str) -> tuple[int, int, int]:
    """Your commits on the default branch, and the lines they added and removed."""
    owner, name = name_with_owner.split("/", 1)
    added = removed = 0
    cursor = None
    while True:
        ref = gql(HISTORY, owner=owner, name=name, author=author_id,
                  cursor=cursor)["repository"]["defaultBranchRef"]
        if not ref:
            return 0, 0, 0
        history = ref["target"]["history"]
        for commit in history["nodes"]:
            added += commit["additions"]
            removed += commit["deletions"]
        if not history["pageInfo"]["hasNextPage"]:
            return history["totalCount"], added, removed
        cursor = history["pageInfo"]["endCursor"]


def main() -> None:
    profile = tomllib.loads((CARD / "profile.toml").read_text(encoding="utf-8"))
    login = os.environ.get("USER_NAME") or profile["github_login"]
    public_only = not profile.get("include_private", False)

    user = gql("query($login: String!) { user(login: $login) { id followers { totalCount } } }",
               login=login)["user"]
    owned_total, owned = repositories(login, "[OWNER]", public_only)
    contributed_total, affiliated = repositories(
        login, "[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]", public_only)

    cache_file = CACHE / "loc.json"
    use_cache = cache_file.exists() and os.environ.get("FORCE_RECOUNT") != "1"
    cache = json.loads(cache_file.read_text()) if use_cache else {}
    kept: dict[str, dict] = {}
    commits = added = removed = 0
    for repo in affiliated:
        # Forks are skipped: walking an upstream's whole history is slow and rarely yours.
        if repo["isFork"] or not repo["defaultBranchRef"]:
            continue
        key = hashlib.sha256(repo["nameWithOwner"].encode()).hexdigest()
        head = repo["defaultBranchRef"]["target"]["oid"]
        entry = cache.get(key)
        if not entry or entry["head"] != head:
            c, a, r = count_repo(repo["nameWithOwner"], user["id"])
            entry = {"head": head, "commits": c, "add": a, "del": r}
        kept[key] = entry
        commits += entry["commits"]
        added += entry["add"]
        removed += entry["del"]

    stats = {
        "repos": owned_total,
        "contributed": contributed_total,
        "stars": sum(r["stargazerCount"] for r in owned),
        "followers": user["followers"]["totalCount"],
        "commits": commits,
        "loc_add": added,
        "loc_del": removed,
    }
    CACHE.mkdir(exist_ok=True)
    cache_file.write_text(json.dumps(kept, indent=1, sort_keys=True) + "\n")
    (CACHE / "stats.json").write_text(json.dumps(stats, indent=1) + "\n")
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
