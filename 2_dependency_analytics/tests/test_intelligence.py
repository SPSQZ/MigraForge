"""Tests for M2 multi-language Migration Intelligence engine."""

from __future__ import annotations

from fastapi.testclient import TestClient

import api

client = TestClient(api.app)


def _mock_csharp_wpf_analysis() -> dict:
    return {
        "repo_id": "wpf-demo",
        "source": "https://github.com/SPSQZ/1_scroller-shot",
        "primary_language": "C#",
        "frameworks": ["WPF"],
        "role": "desktop_ui",
        "platform_flags": ["wpf_ui", "win32_pinvoke", "imaging"],
        "external_dependencies": ["System.Windows", "System.Runtime.InteropServices"],
        "files": [
            {
                "path": "ScreenPano/SettingsStore.cs",
                "language": "C#",
                "line_count": 68,
                "external_dependencies": [],
                "platform_flags": [],
                "functions": [{"name": "Load", "args": []}],
                "classes": [{"name": "SettingsStore"}],
            },
            {
                "path": "ScreenPano/PanoramaBuilder.cs",
                "language": "C#",
                "line_count": 400,
                "external_dependencies": [],
                "platform_flags": ["imaging"],
                "functions": [{"name": "Stitch", "args": ["frames"]}],
                "classes": [{"name": "PanoramaBuilder"}],
            },
            {
                "path": "ScreenPano/ScreenCaptureService.cs",
                "language": "C#",
                "line_count": 116,
                "external_dependencies": ["System.Windows", "System.Runtime.InteropServices"],
                "platform_flags": ["wpf_ui", "win32_pinvoke", "imaging"],
                "functions": [{"name": "CaptureRegion", "args": ["rect"]}],
                "classes": [{"name": "ScreenCaptureService"}],
            },
            {
                "path": "ScreenPano/MainWindow.xaml.cs",
                "language": "C#",
                "line_count": 320,
                "external_dependencies": [],
                "platform_flags": ["wpf_ui"],
                "functions": [],
                "classes": [{"name": "MainWindow"}],
            },
            {
                "path": "ScreenPano.Tests/StitchTests.cs",
                "language": "C#",
                "line_count": 80,
                "external_dependencies": [],
                "platform_flags": [],
                "functions": [],
                "classes": [],
            },
        ],
        "dependency_graph": {
            "edges": [
                {"source": "ScreenPano/MainWindow.xaml.cs", "target": "ScreenPano/ScreenCaptureService.cs", "relation": "references"},
                {"source": "ScreenPano/MainWindow.xaml.cs", "target": "ScreenPano/PanoramaBuilder.cs", "relation": "references"},
                {"source": "ScreenPano/MainWindow.xaml.cs", "target": "ScreenPano/SettingsStore.cs", "relation": "references"},
            ]
        },
    }


def test_smart_targets_for_csharp_wpf_and_flask() -> None:
    res = client.post(
        "/intelligence/targets",
        json={
            "primary_language": "C#",
            "frameworks": ["WPF"],
            "role": "desktop_ui",
            "platform_flags": ["wpf_ui", "win32_pinvoke"],
            "selected_paths": ["ScreenPano/MainWindow.xaml.cs", "ScreenPano/ScreenCaptureService.cs"],
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["recommendations"][0]["id"] == "C# Avalonia"
    assert next(r for r in data["recommendations"] if r["id"] == "Go")["fit"] == "poor"
    assert data["verification_mode"] == "intelligence_only"

    flask_res = client.post(
        "/intelligence/targets",
        json={
            "primary_language": "Python",
            "frameworks": ["Flask"],
            "role": "web_api",
            "platform_flags": ["flask"],
            "selected_paths": ["app.py"],
        },
    )
    assert flask_res.status_code == 200
    assert flask_res.json()["recommendations"][0]["id"] == "FastAPI"
    assert flask_res.json()["verification_mode"] == "intelligence_only"


def test_sandbox_optional_only_for_small_pure_python_scope() -> None:
    small = client.post(
        "/intelligence/targets",
        json={
            "primary_language": "Python",
            "frameworks": [],
            "role": "data_compute",
            "platform_flags": [],
            "selected_paths": ["scores.py"],
        },
    ).json()
    assert small["verification_mode"] == "sandbox_optional"

    large = client.post(
        "/intelligence/targets",
        json={
            "primary_language": "Python",
            "frameworks": [],
            "role": "data_compute",
            "platform_flags": [],
            "selected_paths": ["a.py", "b.py", "c.py", "d.py"],
        },
    ).json()
    assert large["verification_mode"] == "intelligence_only"


def test_full_intelligence_report_for_csharp_wpf_to_avalonia_and_go() -> None:
    analysis = _mock_csharp_wpf_analysis()
    all_paths = [f["path"] for f in analysis["files"]]

    avalonia = client.post(
        "/intelligence/analyze",
        json={"analysis": analysis, "selected_paths": all_paths, "target": "C# Avalonia"},
    )
    assert avalonia.status_code == 200
    rep = avalonia.json()
    assert rep["data_origin"] == "estimated_from_static_signals"
    assert rep["verification_mode"] == "intelligence_only"
    assert any(b["id"] == "win32_pinvoke" for b in rep["blockers"])
    assert len(rep["phases"]) >= 4
    assert rep["markdown_plan"].startswith("# MigraForge Migration Plan: C# → C# Avalonia")
    assert rep["starter_test_file"]["filename"] == "MigrationValidationTests.cs"
    # SettingsStore.cs is a pure leaf and should appear before UI MainWindow.
    phase1 = next(p for p in rep["phases"] if p["phase"] == 1)
    assert "ScreenPano/SettingsStore.cs" in phase1["files"]

    # Poor-fit target (Go for WPF UI) flags target_mismatch and recommends keeping C#.
    go_rep = client.post(
        "/intelligence/analyze",
        json={"analysis": analysis, "selected_paths": all_paths, "target": "Go"},
    ).json()
    assert any(b["id"] == "target_mismatch" for b in go_rep["blockers"])
    assert go_rep["roi_estimate"]["recommend_keep_current"] is True
