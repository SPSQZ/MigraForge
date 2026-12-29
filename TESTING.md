# MigraForge — Testing Guide

Follow these quick checks after pulling `main` to verify all modules and the full UI.

## 1. Run Everything Together

```powershell
cd MigraForge
.\start_all.ps1 -WithFrontend
```

Open **`http://127.0.0.1:5173`**.

*(First time on `4_frontend/`: run `cd 4_frontend && npm install` once.)*

---

## 2. Automated Tests

```powershell
# M1 — Multi-language analyzer, C++ stdlib/build-dir filters, multi-file scopes
cd 1_repo_intelligence
python -m pytest -v

# M2 — Dependency engine, analytics, comparison gating, Migration Intelligence
cd ..\2_dependency_analytics
python -m pytest -v

# M3 — Core engine & handoff tests (Docker tests skip cleanly if images aren't built)
cd ..\3_migration_engine
python -m pytest -v

# M4 — TypeScript & Vite production build
cd ..\4_frontend
npm run build
```

## 3. End-to-End HTTP Smoke Test

With `start_all.ps1` running in another terminal:

```powershell
python .\smoke_test_e2e.py --no-docker      # verifies M1 -> M2 -> M3 links without Docker
python .\smoke_test_e2e.py --require-docker # verifies live Docker execution as well
```

---

## 4. Quick Manual Demo Scenarios in the UI

1. **Multi-language C# WPF repo (`https://github.com/SPSQZ/1_scroller-shot`)**
   - Verify detected stack: `C#`, `WPF`, `desktop_ui`, flags (`wpf_ui`, `win32_pinvoke`, `imaging`).
   - Confirm smart targets rank **`C# Avalonia` (best)** and warn **`Go` (poor)**.
   - Test **Architecture** graph: drag nodes, toggle **Fullscreen** (`Esc` exits), switch `layered` / `folder` / `grid`, click a node to isolate connections.
   - Check **Compatibility**, **Migration Plan** (download `MIGRATION_PLAN.md`), and **Tests & ROI** (download `MigrationValidationTests.cs`).
2. **Small Python slice (`../3_migration_engine/fixtures/score_repo`, pick `scores.py` or `calc.py` → `Rust`/`Go`)**
   - Open **Migration Plan** → scroll to **`Optional · 1–3 File Prototype & Sandbox`**.
   - Click **`Generate Code & Patch`** (works **without Docker**!) → preview generated `.rs`/`.go` + Python bridge + download `changes.patch`.
   - *(Optional)* Click **`Verify Slice in Docker`** once Docker Desktop and M3's 3 images are built.

---

## 5. Building M3's Optional Docker Images (for Live Sandbox Runs)

Inside `3_migration_engine/`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
docker build --network=host -f sandbox_images/python.Dockerfile -t migration-engine-python:latest sandbox_images
docker build --network=host -f sandbox_images/rust.Dockerfile -t migration-engine-rust:latest sandbox_images
docker build --network=host -f sandbox_images/go.Dockerfile -t migration-engine-go:latest sandbox_images
```

Optional environment variables:
- `GEMINI_API_KEY` (on M2) — enriches executive migration summary; deterministic engine works offline when unset.
- `GITHUB_TOKEN` (on M2) — raises GitHub REST API rate limits for live dependency metadata lookups.
