from __future__ import annotations

import json
from pathlib import Path

from .shared.schemas import (
    ArtifactKind,
    ArtifactRef,
    BenchmarkMetrics,
    GeneratedFile,
    TestCaseSpec,
    ValidationResult,
)

MEDIA_TYPES = {
    ".py": "text/x-python",
    ".rs": "text/x-rust",
    ".go": "text/x-go",
    ".toml": "text/plain",
    ".mod": "text/plain",
    ".json": "application/json",
    ".log": "text/plain",
    ".patch": "text/x-diff",
    ".diff": "text/x-diff",
    ".md": "text/markdown",
}


def _safe(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in value) or "export"


class Exporter:
    """Persists generated files, logs, reports and patches as downloadable artifacts."""

    def __init__(self, artifacts_dir: Path | str) -> None:
        self.root = Path(artifacts_dir).resolve()

    def _add(
        self, artifacts: list[ArtifactRef], name: str, path: Path, kind: ArtifactKind
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        size = path.stat().st_size
        artifacts.append(
            ArtifactRef(
                name=name,
                kind=kind,
                path=str(path),
                size_bytes=size,
                media_type=MEDIA_TYPES.get(path.suffix, "application/octet-stream"),
            )
        )

    def export(
        self,
        experiment_id: str,
        target: str,
        generated_files: list[GeneratedFile],
        git_patch: str,
        build_log: str,
        validation: ValidationResult | None,
        benchmarks: BenchmarkMetrics | None,
        tests: list[TestCaseSpec] | None = None,
    ) -> tuple[list[ArtifactRef], str]:
        base = self.root / _safe(experiment_id) / _safe(target)
        artifacts: list[ArtifactRef] = []
        for f in generated_files:
            rel = Path(f.path)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            out = base / "generated" / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(f.content, encoding="utf-8")
            self._add(artifacts, f"generated/{rel.as_posix()}", out, ArtifactKind.FILE)

        patch_path = base / "changes.patch"
        patch_path.write_text(git_patch, encoding="utf-8")
        self._add(artifacts, "changes.patch", patch_path, ArtifactKind.PATCH)

        log_path = base / "build.log"
        log_path.write_text(build_log, encoding="utf-8")
        self._add(artifacts, "build.log", log_path, ArtifactKind.LOG)

        for name, data in [
            ("validation.json", validation.model_dump(mode="json") if validation else {}),
            ("benchmarks.json", benchmarks.model_dump(mode="json") if benchmarks else {}),
            ("tests.json", [t.model_dump(mode="json") for t in (tests or [])]),
        ]:
            p = base / name
            p.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
            self._add(artifacts, name, p, ArtifactKind.REPORT)
        return artifacts, git_patch
