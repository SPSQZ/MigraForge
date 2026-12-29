# MigraForge

**Intelligent software migration before you rewrite a single line.**

<p align="left">
  <a href="#quick-start"><img src="assets/buttons/btn-quickstart.svg" alt="Quick Start" height="46" /></a>
  <a href="TESTING.md"><img src="assets/buttons/btn-testing.svg" alt="Testing & Targets" height="46" /></a>
  <a href="#repository-layout"><img src="assets/buttons/btn-architecture.svg" alt="Architecture" height="46" /></a>
  <a href="#core-capabilities"><img src="assets/buttons/btn-lab.svg" alt="Lab & Export" height="46" /></a>
  <a href="LICENSE"><img src="assets/buttons/btn-license.svg" alt="MIT License" height="46" /></a>
</p>

MigraForge analyzes existing repositories across multiple programming languages, detects dependencies and platform/compatibility blockers, recommends realistic same-family target stacks, generates a dependency-ordered migration roadmap with validation tests, and estimates honest ROI — plus an always-visible **`Lab & Export`** tab for zero-Docker code/interop/patch generation, bounded repair previews, `.zip` exports, and optional Docker sandbox verification.

## Core Capabilities

| Capability | What It Delivers |
| --- | --- |
| **Multi-Language Repo Intelligence** | Scans Python, C#, XAML, C/C++, Go, Rust, JS/TS, Java/Kotlin; parses manifests (`requirements.txt`, `pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`, `*.csproj`); detects frameworks (`Flask`, `FastAPI`, `WPF`, `Gin`, `Axum`, `Express`, `React`, etc.) and platform lock-in flags (`wpf_ui`, `win32_pinvoke`, `imaging`, `async_io`, `ctypes_ffi`). |
| **Multi-File Architecture & Blast Radius** | Interactive, draggable, fullscreen React Flow graph with layered/folder/grid auto-layouts, click-to-focus isolation, filters, MiniMap, and saved custom node positions. |
| **Smart Same-Family Targets & Compatibility** | Suggests realistic peers (e.g., `Flask → FastAPI`, `C# WPF → Avalonia / C++ / Rust`, `C++ → Rust / Go / C#`, `Go → Rust`, `JS → TypeScript`) plus custom targets; flags poor fits, breaking changes, and dependency gaps. |
| **Structured Phased Migration Plan** | Dependency-ordered Phase 1 → N roadmap (leaf modules first, core logic next, UI/OS/API boundaries last), rollback steps, effort ranges, and downloadable `MIGRATION_PLAN.md`. |
| **Validation Tests & Honest Static ROI** | Tailored test checklist, downloadable starter test files (`pytest` / `go test` / `cargo test` / `xUnit` / `vitest`), priority presets, optional cost assumptions, optional Gemini executive summary (`GEMINI_API_KEY`), and **Keep Current Stack** recommendations (*clearly labeled as static estimates, not measured benchmarks*). |
| **Lab & Export (Zero-Docker + Optional Sandbox)** | Always-visible **`Lab & Export`** tab with active Python slices or built-in fixtures (`calc.py`, `scores.py` `dot-v1`): side-by-side Rust/Go diff, `interop_bridge.py`, `Cargo.toml`/`go.mod`, `changes.patch`, Attempt 0 vs 1 bounded length-guard repair preview, `.zip` artifact exports, stored run history/details, and optional isolated Docker verification. |

## Quick Start

```powershell
# Launch all services + frontend (Windows PowerShell)
.\start_all.ps1 -WithFrontend
```

Open **`http://127.0.0.1:5173`**. See [TESTING.md](TESTING.md) for the test checklist, **14 target repos across 5 stacks**, results tracker, and optional Docker setup.

## Repository Layout

- `1_repo_intelligence/` — Multi-language static analyzer, manifest/framework detector, dependency graph & blast radius API (`:8001`)
- `2_dependency_analytics/` — Smart target matrix, compatibility engine, migration planner, validation test generator, dependency replacement & ROI API (`:8002`)
- `3_migration_engine/` — Isolated workspace code/interop/patch prototype generator, `dot-v1` suite, `.zip` exports & optional Docker sandbox engine (`:8003`)
- `4_frontend/` — React + TypeScript + Vite + Tailwind Refractive Liquid Glass 6-tab web app with fluid Light/Dark themes (`:5173`)
- `assets/buttons/` — Self-contained 3D SVG buttons used in `README.md` and `TESTING.md`
- `start_all.ps1` — One-command launcher for all services
- `smoke_test_e2e.py` — End-to-end HTTP smoke test across backend services

## License

This project is licensed under the [MIT License](LICENSE).
