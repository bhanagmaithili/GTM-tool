#!/usr/bin/env python3
"""The one way the daily agent and the deploy check talk to the Feedback board. Python's standard library only.

    feedback_agent.py tasks                         the approved work to build next (build key)
    feedback_agent.py building ID                   started on it
    feedback_agent.py blocked ID --question "..."   stopped to ask an approver
    feedback_agent.py built ID --branch B --commit SHA --what-changed "..." --where "/deals"
    feedback_agent.py built-list                    what's built and waiting for a deploy (live key)
    feedback_agent.py live --sha DEPLOYED_SHA [--ids ID ...]   mark what that deploy carried as live (live key)

The key is read from a file, never from the command line, and is never printed. Set FEEDBACK_API_BASE to point somewhere other than production.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://gtm.beacon.li"
SECRETS = Path.home() / "gtm-secrets"
BUILD_KEY_FILE = SECRETS / "feedback-build.key"
LIVE_KEY_FILE = SECRETS / "feedback-live.key"
TIMEOUT_SECONDS = 30


def _key(env_name: str, default: Path) -> str:
    path = Path(os.environ.get(env_name) or default)
    try:
        return path.read_text().strip()
    except OSError:
        sys.exit(f"There's no key at {path}. An approver makes one in Settings → Feedback.")


def _call(method: str, path: str, key: str, body: dict | None = None) -> dict:
    base = (os.environ.get("FEEDBACK_API_BASE") or DEFAULT_BASE).rstrip("/")
    request = urllib.request.Request(f"{base}/api/v2/feedback{path}", method=method, data=json.dumps(body).encode() if body is not None else None, headers={"X-Beacon-Key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        problem = error.read().decode(errors="replace")
        try:
            problem = json.loads(problem).get("detail") or problem
        except ValueError:
            pass
        sys.exit(f"The board said no ({error.code}): {problem}")
    except urllib.error.URLError as error:
        sys.exit(f"Couldn't reach the board: {error.reason}")


def _carried_by(commit: str | None, sha: str) -> bool:
    """Whether this commit is part of the deployed build, by the local repository's history."""
    if not commit:
        return False
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, sha], capture_output=True).returncode == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Talk to the Feedback board.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tasks")
    building = commands.add_parser("building")
    building.add_argument("id")
    blocked = commands.add_parser("blocked")
    blocked.add_argument("id")
    blocked.add_argument("--question", required=True)
    built = commands.add_parser("built")
    built.add_argument("id")
    built.add_argument("--branch", required=True)
    built.add_argument("--commit", required=True)
    built.add_argument("--what-changed", required=True)
    built.add_argument("--where", required=True)
    commands.add_parser("built-list")
    live = commands.add_parser("live")
    live.add_argument("--sha", required=True, help="The commit production is running.")
    live.add_argument("--ids", nargs="*", help="Only these. Otherwise everything built that this deploy carried.")
    args = parser.parse_args()

    if args.command in ("built-list", "live"):
        key = _key("FEEDBACK_LIVE_KEY_FILE", LIVE_KEY_FILE)
        tasks = _call("GET", "/agent/built", key)["tasks"]
        if args.command == "built-list":
            print(json.dumps(tasks, indent=2))
            return
        wanted = [task for task in tasks if not args.ids or task["id"] in args.ids]
        carried = [task for task in wanted if _carried_by(task["commit_sha"], args.sha)]
        for task in wanted:
            if task not in carried:
                print(f"Skipped {task['id']}: {task['commit_sha'] or 'no commit'} isn't in {args.sha} by this repository's history.")
        if not carried:
            sys.exit("Nothing to mark live.")
        print(json.dumps(_call("POST", "/agent/live", key, {"ids": [task["id"] for task in carried], "deployed_sha": args.sha}), indent=2))
        return

    key = _key("FEEDBACK_BUILD_KEY_FILE", BUILD_KEY_FILE)
    if args.command == "tasks":
        result = _call("GET", "/agent/tasks", key)
    elif args.command == "building":
        result = _call("POST", f"/agent/{args.id}/progress", key, {"state": "building"})
    elif args.command == "blocked":
        result = _call("POST", f"/agent/{args.id}/progress", key, {"state": "blocked", "question": args.question})
    else:
        result = _call("POST", f"/agent/{args.id}/progress", key, {"state": "built", "branch": args.branch, "commit_sha": args.commit, "what_changed": args.what_changed, "where_to_check": args.where})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
