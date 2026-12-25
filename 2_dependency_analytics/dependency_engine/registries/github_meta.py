"""Minimal GitHub REST API client for repository metadata and discovery."""

from __future__ import annotations

import os
import re
from typing import Any

import httpx

GITHUB_API = "https://api.github.com"
_REPO_RE = re.compile(r"github\.com/([^/\s]+)/([^/\s#?]+)")


def _headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "MigraForge/0.1",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def parse_github_repo(url: str | None) -> tuple[str, str] | None:
    """Extract (owner, repo) from a GitHub repository URL."""
    if not url:
        return None
    match = _REPO_RE.search(url)
    if not match:
        return None
    owner = match.group(1)
    repo = match.group(2).removesuffix(".git")
    return owner, repo


def fetch_github_repo_metadata(repo_url: str | None, timeout: float = 6.0) -> dict[str, Any] | None:
    """Fetch stars, license, open issues, pushed_at, and archived status for a GitHub repo."""
    parsed = parse_github_repo(repo_url)
    if not parsed:
        return None
    owner, repo = parsed
    try:
        with httpx.Client(timeout=timeout, headers=_headers()) as client:
            resp = client.get(f"{GITHUB_API}/repos/{owner}/{repo}")
            if resp.status_code != 200:
                return None
            data = resp.json()
            license_info = data.get("license") or {}
            spdx = license_info.get("spdx_id")
            if spdx in {"NOASSERTION", None, ""}:
                spdx = license_info.get("name")
            return {
                "stars": data.get("stargazers_count"),
                "open_issues": data.get("open_issues_count"),
                "license": spdx,
                "last_updated": data.get("pushed_at"),
                "archived": bool(data.get("archived", False)),
                "description": (data.get("description") or "").strip(),
                "repository_url": data.get("html_url") or repo_url,
            }
    except (httpx.HTTPError, ValueError):
        return None


def search_github_repositories(
    query: str,
    language: str | None = None,
    per_page: int = 5,
    timeout: float = 6.0,
) -> list[dict[str, Any]]:
    """Search GitHub repositories as a discovery fallback (useful for Go & C++)."""
    q = f"{query} language:{language}" if language else query
    try:
        with httpx.Client(timeout=timeout, headers=_headers()) as client:
            resp = client.get(
                f"{GITHUB_API}/search/repositories",
                params={"q": q, "sort": "stars", "order": "desc", "per_page": per_page},
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get("items", [])
            results: list[dict[str, Any]] = []
            for repo in items:
                license_info = repo.get("license") or {}
                spdx = license_info.get("spdx_id")
                if spdx in {"NOASSERTION", None, ""}:
                    spdx = license_info.get("name")
                full_name = repo.get("full_name", "")
                results.append(
                    {
                        "name": repo.get("name"),
                        "module_path": f"github.com/{full_name}" if full_name else None,
                        "description": (repo.get("description") or "").strip(),
                        "stars": repo.get("stargazers_count"),
                        "open_issues": repo.get("open_issues_count"),
                        "license": spdx,
                        "last_updated": repo.get("pushed_at"),
                        "archived": bool(repo.get("archived", False)),
                        "repository_url": repo.get("html_url"),
                    }
                )
            return [r for r in results if r.get("name")]
    except (httpx.HTTPError, ValueError):
        return []
