"""Deterministic candidate generation for the dot-v1 compatibility suite."""

from __future__ import annotations

from pathlib import Path

from .handoff_schemas import SuiteDefinition

GONUM_SUM = (
    "gonum.org/v1/gonum v0.15.0 "
    "h1:2lYxjRbTYyxkJxlhC+LvJIx3SsANPdRybu1tGj9/OrQ=\n"
    "gonum.org/v1/gonum v0.15.0/go.mod "
    "h1:xzZVBJBtS+Mz4q0Yl2LJTk+OxOg4jiXZ7qBoM0uISGo=\n"
)

_DEFAULT_PACKAGES = {"rust": "ndarray", "go": "gonum.org/v1/gonum", "python": "numpy"}


def cargo_manifest(package: str) -> str:
    crate = package.split("/")[-1].strip() or "ndarray"
    return (
        '[package]\nname = "migrated_component"\nversion = "0.1.0"\nedition = "2021"\n\n'
        '[dependencies]\nndarray = "0.16.1"\n'
    )


def rust_main(guard_lengths: bool) -> str:
    guard = (
        '    if x.len() != w.len() {\n'
        '        println!("{{\\"error\\": \\"length_mismatch: {} != {}\\"}}", x.len(), w.len());\n'
        '        return;\n'
        '    }\n'
        if guard_lengths
        else ""
    )
    return f'''use ndarray::Array1;
use std::io;

fn parse_vec(s: &str) -> Vec<f64> {{
    let inner = s.trim().trim_start_matches('[').trim_end_matches(']');
    if inner.trim().is_empty() {{ return Vec::new(); }}
    inner.split(',').map(|t| t.trim().parse::<f64>().unwrap()).collect()
}}

fn extract_args(line: &str) -> (Vec<f64>, Vec<f64>) {{
    let pos = line.find("\\"args\\"").unwrap_or(0);
    let rest = &line[pos..];
    let start = rest.find('[').unwrap_or(0);
    let remainder = &rest[start + 1..];
    let mid = remainder.find("],").unwrap_or(remainder.len());
    let first = &remainder[..mid];
    let tail = &remainder[mid + 2..];
    let end = tail.find(']').unwrap_or(tail.len());
    (parse_vec(first), parse_vec(&tail[..end]))
}}

fn main() {{
    let mut input = String::new();
    io::stdin().read_line(&mut input).expect("read stdin");
    let (x, w) = extract_args(&input);
{guard}    let a = Array1::from_vec(x);
    let b = Array1::from_vec(w);
    println!("{{{{\\"result\\": {{}}}}}}", a.dot(&b));
}}
'''


def go_mod() -> str:
    return "module migrated\n\ngo 1.23\n\nrequire gonum.org/v1/gonum v0.15.0\n"


def go_main(guard_lengths: bool) -> str:
    guard = (
        '    if len(x) != len(w) {\n'
        '        fmt.Printf("{\\"error\\": \\"length_mismatch: %d != %d\\"}\\n", len(x), len(w))\n'
        '        return\n'
        '    }\n'
        if guard_lengths
        else ""
    )
    return f'''package main

import (
    "bufio"
    "encoding/json"
    "fmt"
    "os"

    "gonum.org/v1/gonum/floats"
)

type Request struct {{
    Fn   string      `json:"fn"`
    Args [][]float64 `json:"args"`
}}

func main() {{
    scanner := bufio.NewScanner(os.Stdin)
    if !scanner.Scan() {{
        fmt.Println(`{{"error": "empty_input"}}`)
        return
    }}
    var req Request
    if err := json.Unmarshal(scanner.Bytes(), &req); err != nil {{
        fmt.Println(`{{"error": "bad_input"}}`)
        return
    }}
    if len(req.Args) < 2 {{
        fmt.Println(`{{"error": "missing_args"}}`)
        return
    }}
    x, w := req.Args[0], req.Args[1]
{guard}    fmt.Printf("{{\\"result\\": %v}}\\n", floats.Dot(x, w))
}}
'''


def python_driver() -> str:
    return '''"""JSON-lines driver around the reviewed baseline scores.score."""

import json
import sys

from scores import score


def main() -> None:
    req = json.loads(sys.stdin.readline())
    x, w = req["args"]
    try:
        print(json.dumps({"result": score(x, w)}))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))


if __name__ == "__main__":
    main()
'''


def subprocess_bridge(target: str) -> str:
    binary = "target/release/migrated_component" if target == "rust" else "bin/migrated"
    return f'''"""Subprocess JSON-lines bridge; timing includes bridge overhead."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

DEFAULT_BINARY = os.getenv(
    "MIGRATED_BINARY",
    str(Path(__file__).resolve().parent / "{binary}"),
)


class MigratedComponent:
    def __init__(self, binary: str | os.PathLike[str] | None = None) -> None:
        self.binary = str(binary or DEFAULT_BINARY)

    def call(self, fn: str, *args: Any) -> Any:
        payload = json.dumps({{"fn": fn, "args": list(args)}}) + "\\n"
        proc = subprocess.run(
            [self.binary],
            input=payload,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        line = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
        if not line:
            raise RuntimeError("migrated binary returned no output")
        data = json.loads(line)
        if "error" in data:
            raise ValueError(str(data["error"]))
        return data.get("result")

    def score(self, x: list[float], w: list[float]) -> Any:
        return self.call("score", x, w)
'''


def write_candidate(
    workspace: Path,
    target: str,
    package: str | None,
    guard_lengths: bool = False,
    suite: SuiteDefinition | None = None,
) -> list[Path]:
    """Write target source, manifest, bridge, and baseline driver into workspace."""
    workspace.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    if target == "python":
        fixture_scores = Path(__file__).resolve().parent.parent / "fixtures" / "score_repo" / "scores.py"
        files = {
            "scores.py": fixture_scores.read_text(),
            "driver.py": python_driver(),
        }
    elif target == "rust":
        files = {
            "Cargo.toml": cargo_manifest(package or _DEFAULT_PACKAGES["rust"]),
            "src/main.rs": rust_main(guard_lengths),
            "interop_bridge.py": subprocess_bridge("rust"),
        }
    elif target == "go":
        files = {
            "go.mod": go_mod(),
            "go.sum": GONUM_SUM,
            "main.go": go_main(guard_lengths),
            "interop_bridge.py": subprocess_bridge("go"),
        }
    else:
        raise ValueError(f"unsupported target: {target}")

    for rel, content in files.items():
        path = workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    return written
