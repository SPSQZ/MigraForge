"""Generators for starter target-language dependency manifests (Cargo.toml, go.mod)."""

from __future__ import annotations

import re

from schemas import (
    DependencyCandidate,
    DependencyConfigArtifact,
    DependencyMapping,
    TargetLanguage,
)

_VERSION = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?"


def _path(value: str) -> str:
    if not all(
        part not in {"", ".", ".."} and re.fullmatch(r"[a-zA-Z0-9_.~-]+", part)
        for part in value.split("/")
    ):
        raise ValueError("Invalid module path.")
    return value


def _pick_selected_candidate(mapping: DependencyMapping) -> DependencyCandidate | None:
    for cand in mapping.candidates:
        if mapping.recommended_candidate and cand.name != mapping.recommended_candidate:
            continue
        if cand.ecosystem != mapping.target_language or cand.source_package != mapping.source_package:
            raise ValueError("Candidate does not match its dependency mapping.")
        if cand.archived or (cand.compatibility and cand.compatibility.verification == "failed"):
            continue
        return cand
    return None


def generate_cargo_toml(
    mappings: list[DependencyMapping],
    package_name: str = "migrated_module",
    *,
    pin_exact: bool = False,
) -> DependencyConfigArtifact:
    """Generate a starter Cargo.toml for Rust dependency mappings."""
    safe_name = package_name.strip().lower().replace(" ", "_").replace("-", "_") or "migrated_module"
    if not re.fullmatch(r"[a-z0-9_]+", safe_name):
        raise ValueError("Invalid Cargo package name.")
    deps: dict[str, str] = {}
    warnings: list[str] = []

    for mapping in mappings:
        if mapping.target_language != "rust":
            continue
        cand = _pick_selected_candidate(mapping)
        if cand is None:
            warnings.append(f"No Rust candidate found for '{mapping.source_package}'.")
            continue
        if cand.is_stdlib:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", cand.name):
            raise ValueError("Invalid crate name.")
        if not cand.version:
            warnings.append(f"Skipped {cand.name}. A concrete crate version is required.")
            continue
        if not re.fullmatch(_VERSION, cand.version):
            raise ValueError("Invalid crate version.")
        deps[cand.name] = ("=" if pin_exact else "") + cand.version

    lines = [
        "[package]",
        f'name = "{safe_name}"',
        'version = "0.1.0"',
        'edition = "2021"',
        "",
        "[dependencies]",
    ]
    for name in sorted(deps):
        lines.append(f'{name} = "{deps[name]}"')

    return DependencyConfigArtifact(
        target_language="rust",
        filename="Cargo.toml",
        content="\n".join(lines) + "\n",
        included_packages=sorted(deps),
        warnings=warnings,
    )


def generate_go_mod(
    mappings: list[DependencyMapping],
    module_name: str = "example.com/migrated_module",
    go_version: str = "1.23",
) -> DependencyConfigArtifact:
    """Generate a starter go.mod for Go dependency mappings."""
    requires: dict[str, str] = {}
    stdlib_notes: list[str] = []
    skipped: list[str] = []
    warnings: list[str] = []

    for mapping in mappings:
        if mapping.target_language != "go":
            continue
        for candidate in mapping.candidates:
            if candidate.archived:
                msg = f"Skipped archived module {_path(candidate.module_path or candidate.name)}."
                warnings.append(msg)
                skipped.append(f"// {msg}")
        cand = _pick_selected_candidate(mapping)
        if cand is None:
            warnings.append(f"No Go candidate found for '{mapping.source_package}'.")
            continue
        if cand.is_stdlib:
            stdlib_notes.append(
                f"{_path(mapping.source_package)} -> {_path(cand.module_path or cand.name)} (stdlib)"
            )
            continue
        mod_path = _path(cand.module_path or cand.name)
        ver = cand.version
        if not ver or ver in {"latest", "v0.0.0"}:
            warnings.append(f"Skipped {mod_path}. Pin a real version before use.")
            continue
        if not re.fullmatch("v" + _VERSION, ver):
            raise ValueError("Invalid Go module version.")
        requires[mod_path] = ver

    clean_mod = module_name.strip() or "example.com/migrated_module"
    if "/" not in clean_mod:
        clean_mod = f"example.com/{clean_mod}"

    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", go_version):
        raise ValueError("Invalid Go version.")
    lines = [f"module {_path(clean_mod)}", "", f"go {go_version}", *skipped]
    if stdlib_notes:
        lines.append("")
        for note in stdlib_notes:
            lines.append(f"// Standard library replacement: {note}")
    if requires:
        lines.append("")
        lines.append("require (")
        for mod_path in sorted(requires):
            lines.append(f"\t{mod_path} {requires[mod_path]}")
        lines.append(")")

    return DependencyConfigArtifact(
        target_language="go",
        filename="go.mod",
        content="\n".join(lines) + "\n",
        included_packages=sorted(requires),
        warnings=warnings,
    )


def generate_config(
    mappings: list[DependencyMapping],
    target_language: TargetLanguage,
    package_name: str = "migrated_module",
) -> DependencyConfigArtifact:
    """Dispatch dependency config generation for the requested target language."""
    if target_language == "rust":
        return generate_cargo_toml(mappings, package_name=package_name)
    if target_language == "go":
        return generate_go_mod(mappings, module_name=package_name)
    raise ValueError(
        f"Config generation is currently supported for 'rust' and 'go', not '{target_language}'."
    )
