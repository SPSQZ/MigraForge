"""Tests for Member 1 (Repository Intelligence) analysis, blast radius, and handoff APIs."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

M1_ROOT = Path(__file__).resolve().parent.parent
if str(M1_ROOT) not in sys.path:
    sys.path.insert(0, str(M1_ROOT))

import api  # noqa: E402

client = TestClient(api.app)
SCORE_REPO = (M1_ROOT.parent / "3_migration_engine" / "fixtures" / "score_repo").resolve()


def test_health_and_cors() -> None:
    res = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert res.status_code == 200
    assert res.json()["status"] == "ok"
    assert res.headers.get("access-control-allow-origin") == "*"


def test_analyze_prunes_local_sibling_imports() -> None:
    res = client.post("/repo/analyze", json={"source": str(SCORE_REPO)})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total_files"] == 4
    # 'scores' is a local sibling module inside score_repo, not an external package.
    assert "scores" not in data["external_dependencies"]
    assert "numpy" in data["external_dependencies"]
    assert "pytest" in data["external_dependencies"]


def test_handoff_repositories_and_scopes_roundtrip() -> None:
    repo_res = client.post("/repositories", json={"url": str(SCORE_REPO)})
    assert repo_res.status_code == 200, repo_res.text
    repo = repo_res.json()
    repo_id = repo["repo_id"]
    assert client.get(f"/repositories/{repo_id}").status_code == 200

    scope_res = client.post(
        "/scopes",
        json={
            "repo_id": repo_id,
            "scope_id": "score-v1",
            "path": "scores.py",
            "symbol": "score",
        },
    )
    assert scope_res.status_code == 200, scope_res.text
    scope = scope_res.json()
    assert scope["scope_id"] == "score-v1"
    assert scope["symbol"] == "score"
    assert scope["signature"] == "score(x, w)"
    assert "np.dot" in scope["source_code"]
    assert scope["imports"] == ["numpy"]
    assert "report.py:summary" in scope["affected_callers"]
    assert "test_scores.py" in scope["affected_tests"]
    assert scope["files"][0]["path"] == "scores.py"

    fetched = client.get("/scopes/score-v1")
    assert fetched.status_code == 200
    assert fetched.json() == scope
    assert client.get("/scopes/does-not-exist").status_code == 404


def test_missing_symbol_and_missing_file_return_404() -> None:
    repo_res = client.post("/repositories", json={"source": str(SCORE_REPO)})
    repo_id = repo_res.json()["repo_id"]
    assert client.post("/scopes", json={"repo_id": repo_id, "path": "nope.py"}).status_code == 404
    assert (
        client.post("/scopes", json={"repo_id": repo_id, "path": "scores.py", "symbol": "missing_fn"}).status_code
        == 404
    )


def test_dotfile_scope_does_not_strip_leading_dot(tmp_path: Path) -> None:
    (tmp_path / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
    repo_res = client.post("/repositories", json={"source": str(tmp_path)})
    assert repo_res.status_code == 200
    repo_id = repo_res.json()["repo_id"]
    scope_res = client.post("/scopes", json={"repo_id": repo_id, "path": ".gitattributes"})
    assert scope_res.status_code == 200, scope_res.text
    assert scope_res.json()["path"] == ".gitattributes"


def test_multilang_csharp_wpf_and_multi_file_scope(tmp_path: Path) -> None:
    proj = tmp_path / "App"
    proj.mkdir()
    (proj / "App.csproj").write_text(
        '<Project><PropertyGroup><TargetFramework>net8.0-windows</TargetFramework>'
        '<UseWPF>true</UseWPF></PropertyGroup></Project>',
        encoding="utf-8",
    )
    (proj / "ScoreMath.cs").write_text(
        "namespace DemoApp;\npublic static class ScoreMath { public static int Double(int x) => x * 2; }\n",
        encoding="utf-8",
    )
    (proj / "MainWindow.xaml.cs").write_text(
        "using System.Windows;\nusing System.Runtime.InteropServices;\n"
        "namespace DemoApp;\npublic class MainWindow { public void Run() { ScoreMath.Double(2); } }\n",
        encoding="utf-8",
    )
    res = client.post("/repo/analyze", json={"source": str(tmp_path)})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["primary_language"] == "C#"
    assert "WPF" in data["frameworks"]
    assert data["role"] == "desktop_ui"
    assert "win32_pinvoke" in data["platform_flags"]
    assert any(e["source"] == "App/MainWindow.xaml.cs" and e["target"] == "App/ScoreMath.cs" for e in data["dependency_graph"]["edges"])

    # Multi-file scope selection
    sc = client.post(
        "/scopes",
        json={"repo_id": data["repo_id"], "paths": ["App/ScoreMath.cs", "App/MainWindow.xaml.cs"]},
    )
    assert sc.status_code == 200, sc.text
    body = sc.json()
    assert body["selected_paths"] == ["App/ScoreMath.cs", "App/MainWindow.xaml.cs"]
    assert len(body["files"]) == 2


def test_cpp_stdlib_and_build_dirs_and_generic_symbols(tmp_path: Path) -> None:
    src = tmp_path / "native"
    src.mkdir()
    (src / "main.cpp").write_text(
        "#include <cctype>\n#include <cstring>\n#include <fstream>\n#include <unordered_map>\n"
        "#include <windows.h>\nint main() { return 0; }\n",
        encoding="utf-8",
    )
    pub = tmp_path / "win-x64"
    pub.mkdir()
    (pub / "junk.cs").write_text("class Junk {}", encoding="utf-8")
    d1 = tmp_path / "desktop"
    d2 = tmp_path / "desktop_other"
    d1.mkdir()
    d2.mkdir()
    (d1 / "Program.cs").write_text("class Program { static void Main() {} }", encoding="utf-8")
    (d2 / "Program.cs").write_text("class Program { static void Main() { Program.Main(); } }", encoding="utf-8")

    res = client.post("/repo/analyze", json={"source": str(tmp_path)}).json()
    paths = {f["path"] for f in res["files"]}
    assert "win-x64/junk.cs" not in paths
    for std_hdr in ("cctype", "cstring", "fstream", "unordered_map"):
        assert std_hdr not in res["external_dependencies"]
    assert "windows.h" in res["external_dependencies"]
    assert not any(e["source"] == "desktop_other/Program.cs" and e["target"] == "desktop/Program.cs" for e in res["dependency_graph"]["edges"])
