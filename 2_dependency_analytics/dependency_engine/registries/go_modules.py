"""Minimal Go module proxy client."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

GO_PROXY_BASE = "https://proxy.golang.org"


def fetch_go_module_latest(module_path: str, timeout: float = 6.0) -> dict[str, Any] | None:
    """Fetch latest tagged version info from proxy.golang.org for a Go module path."""
    if not module_path or module_path in {"net/http", "image", "encoding/json", "regexp"}:
        # Go stdlib packages don't exist on proxy.golang.org as external modules.
        return None
    if "." not in module_path.split("/")[0]:
        # Standard library packages do not have a domain in their first path segment.
        return None
    # Note: Go proxy requires uppercase letters encoded as '!lower', simplified here for lowercase paths.
    encoded = "".join(f"!{ch.lower()}" if ch.isupper() else ch for ch in module_path)
    url = f"{GO_PROXY_BASE}/{quote(encoded, safe='/!')}/@latest"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return None
            data = resp.json()
            if not isinstance(data, dict):
                return None
            return {
                "module_path": module_path,
                "version": data.get("Version"),
                "last_updated": data.get("Time"),
            }
    except (httpx.HTTPError, ValueError):
        return None
