"""List, and with ``--apply`` delete, remote branches whose work is already on the default branch.

Run on the maintainer's machine with an authenticated GitHub CLI (``gh auth login``)::

    python scripts/prune_merged_branches.py              # dry run: prints what would go
    python scripts/prune_merged_branches.py --apply      # deletes exactly those branches

A branch is deleted only when ALL of these hold, otherwise it is kept and reported:

* it is not the default branch and no open pull request uses it as its head;
* either GitHub's compare API reports it 0 commits ahead of the default branch (every commit is
  reachable from it), or its current head SHA is the head SHA of a pull request that was merged
  (covers squash merges, whose commits are not ancestors of the default branch).

A branch that moved after its pull request merged, or that never had a merged pull request and
carries its own commits, is kept for a human decision. Deleted branch commits stay reachable from
the default branch or from the merged pull request's ``refs/pull/N/head``; the printed name/SHA
list is enough to restore any of them with ``git push origin <sha>:refs/heads/<name>``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess  # nosec B404 - fixed argv to the GitHub CLI, no shell
import sys
from urllib.parse import quote


def _gh(*args: str) -> str:
    gh = shutil.which("gh")
    if gh is None:
        raise SystemExit("GitHub CLI 'gh' not found; install it and run 'gh auth login'")
    completed = subprocess.run(  # nosec B603 - argv list, no shell
        [gh, *args], check=True, capture_output=True, text=True
    )
    return completed.stdout


def _paged(path: str) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        separator = "&" if "?" in path else "?"
        batch = json.loads(_gh("api", f"{path}{separator}per_page=100&page={page}"))
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def _current_repo() -> str:
    return _gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="owner/name; defaults to the repository of the current checkout")
    parser.add_argument("--apply", action="store_true", help="delete the listed branches (default: dry run)")
    args = parser.parse_args()

    repo = args.repo or _current_repo()
    default = json.loads(_gh("api", f"repos/{repo}"))["default_branch"]
    pulls = _paged(f"repos/{repo}/pulls?state=all")
    open_heads = {p["head"]["ref"] for p in pulls if p["state"] == "open"}
    merged_head_shas = {p["head"]["sha"] for p in pulls if p.get("merged_at")}
    branches = _paged(f"repos/{repo}/branches")

    to_delete: list[tuple[str, str, str]] = []
    kept: list[tuple[str, str]] = []
    for branch in branches:
        name, sha = branch["name"], branch["commit"]["sha"]
        if name == default:
            continue
        if name in open_heads:
            kept.append((name, "open pull request"))
            continue
        if sha in merged_head_shas:
            to_delete.append((name, sha, "head is a merged pull request head"))
            continue
        compare = json.loads(_gh("api", f"repos/{repo}/compare/{quote(default, safe='')}...{quote(sha, safe='')}"))
        if compare["ahead_by"] == 0:
            to_delete.append((name, sha, f"0 commits ahead of {default}"))
        else:
            kept.append((name, f"{compare['ahead_by']} commit(s) not on {default}; review manually"))

    for name, reason in sorted(kept):
        print(f"KEEP    {name}  ({reason})")
    for name, sha, reason in sorted(to_delete):
        print(f"DELETE  {name}  {sha}  ({reason})")
    print(f"{len(to_delete)} to delete, {len(kept)} kept, mode={'apply' if args.apply else 'dry-run'}")

    if not args.apply:
        return 0
    failures = 0
    for name, _sha, _reason in to_delete:
        try:
            _gh("api", "-X", "DELETE", f"repos/{repo}/git/refs/heads/{quote(name, safe='/')}")
        except subprocess.CalledProcessError as error:
            failures += 1
            print(f"FAILED  {name}: {error.stderr.strip()}", file=sys.stderr)
    print(f"deleted {len(to_delete) - failures}, failed {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
