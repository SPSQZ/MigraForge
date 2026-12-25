"""Unified package discovery combining curated seeds, live registries, and local caching."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from schemas import DependencyCandidate, TargetLanguage

from .registries.crates_io import fetch_crate_metadata, search_crates
from .registries.github_meta import (
    fetch_github_repo_metadata,
    search_github_repositories,
)
from .registries.go_modules import fetch_go_module_latest
from .seed_catalog import get_seed_candidates

DEFAULT_CACHE_PATH = Path(__file__).resolve().parent.parent / ".cache" / "registry_cache.json"
DEFAULT_TTL_SECONDS = 6 * 3600  # 6 hours


class _JsonCache:
    def __init__(self, path: Path = DEFAULT_CACHE_PATH, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        self.path = path
        self.ttl_seconds = ttl_seconds
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if not isinstance(item, dict):
            return None
        ts = item.get("ts", 0)
        if not isinstance(ts, (int, float)) or time.time() - ts > self.ttl_seconds:
            return None
        value = item.get("value")
        return value if isinstance(value, dict) else None

    def set(self, key: str, value: Any) -> None:
        self._data[key] = {"ts": time.time(), "value": value}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        except OSError:
            pass


def _enrich_candidate(
    candidate: DependencyCandidate,
    cache: _JsonCache | None,
) -> DependencyCandidate:
    """Enrich a seed candidate with live registry + GitHub metadata when reachable."""
    updated = candidate.model_copy(deep=True)
    enriched_any = False

    if updated.ecosystem == "rust" and not updated.is_stdlib:
        cache_key = f"crates:{updated.name}"
        meta = cache.get(cache_key) if cache else None
        if meta is None:
            meta = fetch_crate_metadata(updated.name)
            if cache and meta is not None:
                cache.set(cache_key, meta)
        if meta:
            updated.version = meta.get("version") or updated.version
            updated.downloads = meta.get("downloads")
            updated.repository_url = meta.get("repository_url") or updated.repository_url
            updated.homepage_url = meta.get("homepage_url") or updated.homepage_url
            updated.last_updated = meta.get("last_updated") or updated.last_updated
            if not updated.description and meta.get("description"):
                updated.description = meta["description"]
            enriched_any = True

    if updated.ecosystem == "go" and not updated.is_stdlib and updated.module_path:
        cache_key = f"go_proxy:{updated.module_path}"
        meta = cache.get(cache_key) if cache else None
        if meta is None:
            meta = fetch_go_module_latest(updated.module_path)
            if cache and meta is not None:
                cache.set(cache_key, meta)
        if meta:
            updated.version = meta.get("version") or updated.version
            updated.last_updated = meta.get("last_updated") or updated.last_updated
            enriched_any = True

    if updated.repository_url and not updated.is_stdlib:
        gh_key = f"github:{updated.repository_url}"
        gh = cache.get(gh_key) if cache else None
        if gh is None:
            gh = fetch_github_repo_metadata(updated.repository_url)
            if cache and gh is not None:
                cache.set(gh_key, gh)
        if gh:
            updated.stars = gh.get("stars")
            updated.open_issues = gh.get("open_issues")
            updated.license = gh.get("license") or updated.license
            updated.last_updated = gh.get("last_updated") or updated.last_updated
            updated.archived = updated.archived or bool(gh.get("archived", False))
            enriched_any = True

    if enriched_any:
        updated.source = "hybrid"
    return updated


def discover_candidates(
    source_package: str,
    target_language: TargetLanguage,
    *,
    use_live_apis: bool = True,
    max_candidates: int = 5,
    enable_cache: bool = True,
) -> list[DependencyCandidate]:
    """Discover replacement candidates for a Python package in the target language."""
    pkg = source_package.strip().lower()
    if target_language == "python":
        return []

    cache = _JsonCache() if (use_live_apis and enable_cache) else None
    candidates = get_seed_candidates(pkg, target_language)

    if use_live_apis:
        if candidates:
            candidates = [_enrich_candidate(c, cache) for c in candidates]
        else:
            # Unknown library outside the curated seed catalog: query registries directly.
            if target_language == "rust":
                for hit in search_crates(pkg, per_page=max_candidates):
                    candidates.append(
                        DependencyCandidate(
                            name=hit["name"],
                            ecosystem="rust",
                            source_package=pkg,
                            version=hit.get("version"),
                            description=hit.get("description", ""),
                            downloads=hit.get("downloads"),
                            repository_url=hit.get("repository_url"),
                            homepage_url=hit.get("homepage_url"),
                            last_updated=hit.get("last_updated"),
                            source="crates_io",
                            caveats=[
                                "Auto-discovered from crates.io; verify functional equivalence manually."
                            ],
                        )
                    )
            else:
                lang_label = "go" if target_language == "go" else "c++"
                for hit in search_github_repositories(
                    f"{pkg} alternative", language=lang_label, per_page=max_candidates
                ):
                    candidates.append(
                        DependencyCandidate(
                            name=hit["name"],
                            ecosystem=target_language,
                            source_package=pkg,
                            module_path=hit.get("module_path"),
                            description=hit.get("description", ""),
                            stars=hit.get("stars"),
                            open_issues=hit.get("open_issues"),
                            license=hit.get("license"),
                            last_updated=hit.get("last_updated"),
                            archived=bool(hit.get("archived", False)),
                            repository_url=hit.get("repository_url"),
                            source="github",
                            caveats=[
                                "Auto-discovered via GitHub search; verify API coverage manually."
                            ],
                        )
                    )

    # Deduplicate by lowercase name while preserving order.
    seen: set[str] = set()
    unique: list[DependencyCandidate] = []
    for cand in candidates:
        key = cand.name.lower()
        if key not in seen:
            seen.add(key)
            unique.append(cand)
    return unique[:max_candidates]
