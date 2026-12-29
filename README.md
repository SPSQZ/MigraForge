# MigraForge

**Intelligent software migration before you rewrite a single line.**

MigraForge analyzes existing repositories across multiple programming languages, detects dependencies and platform/compatibility blockers, recommends realistic same-family target stacks, generates a dependency-ordered migration roadmap with validation tests, and estimates honest ROI — with **optional** zero-Docker prototype/patch generation and Docker sandbox verification for small pure-Python slices (`1–3` files → Rust/Go).

## Core Capabilities

| Capability | What It Delivers |
| --- | --- |
| **Multi-Language Repo Intelligence** | Scans Python, C#, XAML, C/C++, Go, Rust, JS/TS, Java/Kotlin; parses manifests (`requirements.txt`, `pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`, `*.csproj`); detects frameworks (`Flask`, `FastAPI`, `WPF`, `Gin`, `Axum`, `Express`, `React`, etc.) and platform lock-in flags (`wpf_ui`, `win32_pinvoke`, `imaging`, `async_io`, `ctypes_ffi`). |
| **Multi-File Architecture & Blast Radius** | Interactive, draggable, fullscreen React Flow graph with layered/folder/grid auto-layouts, click-to-focus isolation, filters, MiniMap, and saved custom node positions. |
| **Smart Same-Family Targets & Compatibility** | Suggests realistic peers (e.g., `Flask → FastAPI`, `C# WPF → Avalonia / C++ / Rust`, `C++ → Rust / Go / C#`, `Go → Rust`, `JS → TypeScript`) plus custom targets; flags poor fits, breaking changes, and dependency gaps. |
| **Structured Phased Migration Plan** | Dependency-ordered Phase 1 → N roadmap (leaf modules first, core logic next, UI/OS/API boundaries last), rollback steps, effort ranges, and downloadable `MIGRATION_PLAN.md`. |
| **Validation Tests & Honest Static ROI** | Tailored test checklist, downloadable starter test files (`pytest` / `go test` / `cargo test` / `xUnit` / `vitest`), priority presets, optional cost assumptions, and **Keep Current Stack** recommendations (*clearly labeled as static estimates, not measured benchmarks*). |
| **Optional Prototype, Patch & Docker Sandbox** | For `1–3` pure-Python files → Rust/Go: generates migrated code, Python interop bridge, and downloadable `changes.patch` **without Docker**, plus optional isolated Docker verification when Docker Desktop is ready. |

## Quick Start

```powershell
# Launch all services + frontend (Windows PowerShell)
.\start_all.ps1 -WithFrontend
```

Open **`http://127.0.0.1:5173`**. See [TESTING.md](TESTING.md) for teammate verification steps and Docker setup.

## Repository Layout

- `1_repo_intelligence/` — Multi-language static analyzer, manifest/framework detector, dependency graph & blast radius API (`:8001`)
- `2_dependency_analytics/` — Smart target matrix, compatibility engine, migration planner, validation test generator, dependency replacement & ROI API (`:8002`)
- `3_migration_engine/` — Isolated workspace code/interop/patch prototype generator & optional Docker sandbox engine (`:8003`)
- `4_frontend/` — React + TypeScript + Vite + Tailwind Refractive Liquid Glass web app with fluid Light/Dark themes (`:5173`)
- `start_all.ps1` — One-command launcher for all services
- `smoke_test_e2e.py` — End-to-end HTTP smoke test across backend services

## License

This project is licensed under the [MIT License](LICENSE).
