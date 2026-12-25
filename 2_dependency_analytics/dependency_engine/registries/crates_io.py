"""Minimal crates.io API client with timeouts and safe error handling."""

from __future__ import annotations

from typing import Any

import httpx

CRATES_API = "https://crates.io/api/v1"
USER_AGENT = "MigraForge/0.1 (migration-experiment hackathon tool)"


def fetch_crate_metadata(name: str, timeout: float = 6.0) -> dict[str, Any] | None:
    """Fetch metadata for a single crate from crates.io."""
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(f"{CRATES_API}/crates/{name}")
            if resp.status_code != 200:
                return None
            payload = resp.json()
            crate = payload.get("crate")
            if not isinstance(crate, dict):
                return None
            return {
                "name": crate.get("name") or name,
                "version": crate.get("max_stable_version") or crate.get("newest_version"),
                "description": (crate.get("description") or "").strip(),
                "downloads": crate.get("downloads"),
                "repository_url": crate.get("repository"),
                "homepage_url": crate.get("homepage"),
                "last_updated": crate.get("updated_at"),
            }
    except (httpx.HTTPError, ValueError):
        return None


def search_crates(query: str, per_page: int = 5, timeout: float = 6.0) -> list[dict[str, Any]]:
    """Search crates.io for candidate Rust crates."""
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(
                f"{CRATES_API}/crates",
                params={"q": query, "per_page": per_page},
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get("crates", [])
            results: list[dict[str, Any]] = []
            for crate in items:
                results.append(
                    {
                        "name": crate.get("name"),
                        "version": crate.get("max_stable_version") or crate.get("newest_version"),
                        "description": (crate.get("description") or "").strip(),
                        "downloads": crate.get("downloads"),
                        "repository_url": crate.get("repository"),
                        "homepage_url": crate.get("homepage"),
                        "last_updated": crate.get("updated_at"),
                    }
                )
            return [r for r in results if r.get("name")]
    except (httpx.HTTPError, ValueError):
        return []
