"""Minimal GitHub REST client for CI automation (uses the workflow's GITHUB_TOKEN; stdlib only)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")


class GitHub:
    def __init__(self, repo: str | None = None, token: str | None = None) -> None:
        self.repo = repo or os.environ["GITHUB_REPOSITORY"]
        self.token = token or os.environ["GITHUB_TOKEN"]

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        url = path if path.startswith("http") else f"{API}/repos/{self.repo}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            if err.code == 404 and method == "GET":
                return None
            raise RuntimeError(f"{method} {url} -> {err.code}: {err.read().decode()[:300]}") from err

    def paginate(self, path: str, **params: str) -> list[Any]:
        items: list[Any] = []
        page = 1
        while True:
            query = urllib.parse.urlencode({**params, "per_page": "100", "page": str(page)})
            batch = self.request("GET", f"{path}?{query}") or []
            items += batch
            if len(batch) < 100:
                return items
            page += 1

    # ------------------------------------------------------------------ issues
    def issues(self, state: str = "all") -> list[dict[str, Any]]:
        return [i for i in self.paginate("/issues", state=state) if "pull_request" not in i]

    def find_by_marker(self, marker: str, state: str = "all") -> dict[str, Any] | None:
        for issue in self.issues(state):
            if marker in (issue.get("body") or ""):
                return issue
        return None

    def create_issue(self, title: str, body: str, labels: list[str]) -> dict[str, Any]:
        result: dict[str, Any] = self.request("POST", "/issues", {"title": title, "body": body, "labels": labels})
        return result

    def comment(self, number: int, body: str) -> None:
        self.request("POST", f"/issues/{number}/comments", {"body": body})

    def comments(self, number: int) -> list[dict[str, Any]]:
        return self.paginate(f"/issues/{number}/comments")

    def set_state(self, number: int, state: str, reason: str | None = None) -> None:
        body: dict[str, Any] = {"state": state}
        if reason:
            body["state_reason"] = reason
        self.request("PATCH", f"/issues/{number}", body)

    def add_labels(self, number: int, labels: list[str]) -> None:
        self.request("POST", f"/issues/{number}/labels", {"labels": labels})
