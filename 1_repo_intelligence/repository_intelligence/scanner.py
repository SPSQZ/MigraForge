from pathlib import Path
from typing import Dict, List

IGNORE_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".mypy_cache",
    ".pytest_cache",
    ".next",
    ".vs",
    "bin",
    "obj",
    "out",
    "target",
    "publish",
    "coverage",
    "win-x64",
    "win-x86",
    "linux-x64",
    "osx-x64",
    "osx-arm64",
}

EXTENSION_LANGUAGE_MAP = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".h": "C++",
    ".c": "C",
    ".java": "Java",
    ".kt": "Kotlin",
    ".cs": "C#",
    ".xaml": "XAML",
    ".csproj": "XML",
    ".sln": "Solution",
    ".html": "HTML",
    ".css": "CSS",
    ".sh": "Shell",
    ".json": "JSON",
    ".toml": "TOML",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".md": "Markdown",
}


def detect_language(path: Path) -> str:
    return EXTENSION_LANGUAGE_MAP.get(path.suffix.lower(), "Other")


def scan_repository(root: Path) -> tuple[List[dict], Dict[str, int]]:
    files: List[dict] = []
    language_counts: Dict[str, int] = {}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in IGNORE_DIRS for part in path.parts):
            continue

        rel_path = path.relative_to(root).as_posix()
        lang = detect_language(path)
        size = path.stat().st_size

        try:
            line_count = sum(1 for _ in path.open("r", encoding="utf-8", errors="ignore"))
        except OSError:
            line_count = 0

        language_counts[lang] = language_counts.get(lang, 0) + 1
        files.append(
            {
                "abs_path": path,
                "path": rel_path,
                "language": lang,
                "size_bytes": size,
                "line_count": line_count,
            }
        )

    return files, language_counts
