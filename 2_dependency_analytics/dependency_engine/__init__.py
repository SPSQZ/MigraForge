"""Dependency Replacement Engine for MigraForge (Member 2)."""

from .candidate_ranker import rank_candidates
from .compatibility import (
    HttpSandboxRunner,
    MockSandboxRunner,
    SandboxRunner,
    evaluate_compatibility,
)
from .config_generator import generate_cargo_toml, generate_config, generate_go_mod
from .package_search import discover_candidates
from .usage_analyzer import analyze_scope_usage, analyze_sources

__all__ = [
    "HttpSandboxRunner",
    "MockSandboxRunner",
    "SandboxRunner",
    "analyze_scope_usage",
    "analyze_sources",
    "discover_candidates",
    "evaluate_compatibility",
    "generate_cargo_toml",
    "generate_config",
    "generate_go_mod",
    "rank_candidates",
]
