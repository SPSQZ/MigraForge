# MigraForge

**Intelligent software migration before you rewrite a single line.**

<p align="left">
  <a href="https://migraforge.onrender.com/"><img src="assets/buttons/btn-live.svg" alt="Live App" height="44" /></a>
  <a href="#quick-start"><img src="assets/buttons/btn-quickstart.svg" alt="Quick Start" height="44" /></a>
  <a href="TESTING.md"><img src="assets/buttons/btn-testing.svg" alt="Testing & Targets" height="44" /></a>
  <a href="#repository-layout"><img src="assets/buttons/btn-architecture.svg" alt="Architecture" height="44" /></a>
  <a href="LICENSE"><img src="assets/buttons/btn-license.svg" alt="MIT License" height="44" /></a>
</p>

<p align="left">
  <img src="assets/buttons/badge-status.svg" alt="Status: Live (Render)" height="28" />
  <img src="assets/buttons/badge-event.svg" alt="Event: Zyrelyx Hackathon" height="28" />
  <img src="assets/buttons/badge-ai.svg" alt="AI: Gemini 2.5 + Static" height="28" />
  <img src="assets/buttons/badge-safety.svg" alt="Safety: Read-Only Repo" height="28" />
</p>
<p align="left">
  <img src="assets/buttons/badge-languages.svg" alt="Languages: 8+ Supported" height="28" />
  <img src="assets/buttons/badge-sandbox.svg" alt="Sandbox: Py · Rust · Go" height="28" />
  <img src="assets/buttons/badge-license.svg" alt="License: MIT" height="28" />
</p>

**Live App:** [migraforge.onrender.com](https://migraforge.onrender.com/) · *(Free Render backends wake in ~30s after idle time. Because Render doesn't support Docker-in-Docker, `Run Docker Suite` executes locally inside isolated Python, Rust, and Go Docker sandboxes — demonstrated in our demo video and submission bundle — while code generation, interop bridges, unified patches, repair previews, and `.zip` exports all work live online.)*

MigraForge analyzes existing repositories across multiple programming languages, detects dependencies and platform/compatibility blockers, recommends realistic same-family target stacks, generates a dependency-ordered migration roadmap with validation tests, and estimates honest ROI — plus an always-visible **`Lab & Export`** tab for prototype/interop/patch generation, bounded repair previews, `.zip` exports, and isolated Docker sandbox verification.

## Core Capabilities

| Capability | What It Delivers |
| --- | --- |
| **Multi-Language Repo Intelligence** | Scans Python, C#, XAML, C/C++, Go, Rust, JS/TS, Java/Kotlin; parses manifests (`requirements.txt`, `pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`, `*.csproj`); detects frameworks (`Flask`, `FastAPI`, `WPF`, `WinForms`, `Gin`, `Axum`, `Express`, `React`, etc.) and platform lock-in flags (`wpf_ui`, `win32_pinvoke`, `imaging`, `async_io`, `ctypes_ffi`). |
| **Multi-File Architecture & Blast Radius** | Interactive, draggable, fullscreen React Flow graph with layered/folder/grid auto-layouts, click-to-focus isolation, filters, MiniMap, and saved custom node positions. |
| **Smart Same-Family Targets & Compatibility** | Suggests realistic peers (e.g., `Flask → FastAPI`, `C# WPF → Avalonia / C++ / Rust`, `C++ → Rust / Go / C#`, `Go → Rust`, `JS → TypeScript`) plus custom targets; flags poor fits, breaking changes, and dependency gaps. |
| **Structured Phased Migration Plan** | Dependency-ordered Phase 1 → N roadmap (leaf modules first, core logic next, UI/OS/API boundaries last), rollback steps, effort ranges, and downloadable `MIGRATION_PLAN.md`. |
| **Validation Tests & Honest Static ROI** | Tailored test checklist, downloadable starter test files (`pytest` / `go test` / `cargo test` / `xUnit` / `vitest`), priority presets, optional cost assumptions, grounded Gemini executive summaries (`GEMINI_API_KEY`), and **Keep Current Stack** recommendations (*clearly labeled as static estimates, not measured benchmarks*). |
| **Lab & Export (Code Gen + Docker Sandboxes)** | Always-visible **`Lab & Export`** tab with active Python slices or built-in fixtures (`calc.py`, `scores.py` `dot-v1`): side-by-side Rust/Go diff, `interop_bridge.py`, `Cargo.toml`/`go.mod`, `changes.patch`, Attempt 0 vs 1 bounded length-guard repair preview, `.zip` artifact exports, stored run history/details, and isolated Python, Rust, and Go Docker parity verification (with instant preview fallback when Docker isn't running). |

## Quick Start

```powershell
# Launch all services + frontend locally (Windows PowerShell)
.\start_all.ps1 -WithFrontend
```

Open **`http://127.0.0.1:5173`**. See [TESTING.md](TESTING.md) for the test checklist, **14 target repos across 5 stacks**, results tracker, and local Docker setup.

## Live Services (Render Blueprint)

- **Frontend UI:** `https://migraforge.onrender.com`
- **M1 API:** `https://migraforge-m1.onrender.com/docs`
- **M2 API:** `https://migraforge-m2.onrender.com/docs`
- **M3 API:** `https://migraforge-m3.onrender.com/docs`

## Repository Layout

- `1_repo_intelligence/` — Multi-language static analyzer, manifest/framework detector, dependency graph & blast radius API (`:8001`)
- `2_dependency_analytics/` — Smart target matrix, compatibility engine, migration planner, validation test generator, dependency replacement & ROI API (`:8002`)
- `3_migration_engine/` — Isolated workspace code/interop/patch prototype generator, `dot-v1` / scope-specific suites, `.zip` exports & Docker sandbox engine (`:8003`)
- `4_frontend/` — React + TypeScript + Vite + Tailwind Refractive Liquid Glass 6-tab web app with fluid Light/Dark themes (`:5173`)
- `assets/buttons/` — Self-contained 3D SVG buttons & status badges used in `README.md` and `TESTING.md`
- `render.yaml` — One-click Render Blueprint configuration for all 4 services
- `start_all.ps1` — One-command launcher for all local services
- `smoke_test_e2e.py` — End-to-end HTTP + Docker smoke test across backend services

## License

This project is licensed under the [MIT License](LICENSE).
