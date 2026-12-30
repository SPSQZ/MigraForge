# MigraForge — Testing Guide & Target Projects

<p align="left">
  <a href="README.md"><img src="assets/buttons/btn-readme.svg" alt="Back to README" height="44" /></a>
  <a href="#4-target-test-projects--results"><img src="assets/buttons/btn-testing.svg" alt="Testing & Targets" height="44" /></a>
  <a href="#3-manual-checks-in-the-ui"><img src="assets/buttons/btn-lab.svg" alt="Lab & Export" height="44" /></a>
</p>

Follow these checks after pulling `main` to verify all modules, record results across different stacks, and flag any bugs or ideas.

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

With `start_all.ps1` running in another terminal:

```powershell
python .\smoke_test_e2e.py --no-docker      # verifies M1 -> M2 -> M3 without Docker
python .\smoke_test_e2e.py --require-docker # verifies live Docker execution as well
```

---

## 3. Manual Checks in the UI

1. **Multi-language repo flow (`Analyze & Scope` → `Architecture` → `Compatibility` → `Migration Plan` → `Tests & ROI`)**
   - Import a repo URL or local path from the table below.
   - Verify detected language, frameworks, and platform flags.
   - Test **Architecture** graph: drag nodes, switch `layered` / `folder` / `grid`, click a node to isolate links, toggle **Fullscreen** (`Esc` exits), check Light & Dark themes.
   - Check **Compatibility**, download **`MIGRATION_PLAN.md`**, and inspect **Tests & ROI** (including *Keep Current Stack* logic and starter test file download).
2. **`Lab & Export` tab (always visible — works without Docker)**
   - Works even when your active repo is C#/C++/JS using built-in fixtures (`calc.py` pure numeric + `scores.py` `numpy.dot` `dot-v1`), **or** switches automatically to your active `1–3` pure-Python file scope.
   - Click **`Generate Prototype`** for both **Rust** and **Go** → check **Side-by-Side**, **All Files** (`interop_bridge.py`, `Cargo.toml`/`go.mod`), **Unified Patch** (`changes.patch`), and **`Export .zip`**.
   - On **`scores.py (dot-v1)`**, toggle **`Apply length-guard repair`** to compare Attempt 0 (unguarded) vs Attempt 1 (explicit `length_mismatch` guard).
   - Check **`dot-v1` suite cases**, **Stored Runs**, run detail panel, and `.zip` export buttons.
   - *(Optional)* Click **`Run Docker Suite`** once Docker Desktop and the 3 sandbox images are built. Docker verification is **feature/function-wise only** (`SuiteDefinition` with `fn`, `arg_order`, `scope_id`, up to 64 cases via `POST /runner/suites` or inline `suite` in `POST /runner/compatibility`) — never a whole-project Docker gate.

---

## 4. Target Test Projects & Results

Pick 2–3 repos across different categories, run them through MigraForge, and update your row (`PASS` / `ISSUE` + short note of anything wrong or noisy).

### A. Python (Flask / FastAPI / Pure Numeric)

| # | Project / Path | Target to Try | What to Check | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | `../3_migration_engine/fixtures/score_repo` (`calc.py`, `scores.py`) | `Rust` & `Go` | `Lab & Export` code gen, interop bridge, repair guard diff, `.zip` export, optional Docker `dot-v1` | [ ] Pending | Tested zero-Docker API; Docker pending |
| 2 | https://github.com/miguelgrinberg/microblog | `FastAPI` | Flask detection, blueprint/template blockers, DB/ORM mappings, phased plan | [ ] Pending | |
| 3 | https://github.com/miguelgrinberg/microblog-api | `FastAPI` | REST API detection, auth/migration dependency flags | [ ] Pending | |
| 4 | https://github.com/fastapi/full-stack-fastapi-template | `Go` / Keep current | Multi-language Python + TS repo detection, *Keep Current Stack* ROI | [ ] Pending | |

### B. JavaScript / TypeScript (Express / Fastify)

| # | Project / Path | Target to Try | What to Check | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| 5 | https://github.com/gothinkster/node-express-realworld-example-app | `Fastify` / `TypeScript` | `package.json` parsing, Express route detection, internal edges | [ ] Pending | |
| 6 | https://github.com/fastify/demo | `TypeScript` / `Go` | Fastify detection, clean graph without `node_modules` noise | [ ] Pending | |
| 7 | https://github.com/leosuncin/fastify-example | `TypeScript` | Small fast-clone smoke test across all 6 tabs | [ ] Pending | |

### C. C# / Desktop UI (WPF / .NET)

| # | Project / Path | Target to Try | What to Check | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| 8 | https://github.com/SPSQZ/1_scroller-shot | `C# Avalonia` vs `Go` | `WPF` + `win32_pinvoke` + `imaging` flags; Avalonia ranked best, Go warned poor | [x] Tested | 27 internal edges, 4 blockers, `MigrationValidationTests.cs` |

### D. C / C++ (CMake / Native Headers)

| # | Project / Path | Target to Try | What to Check | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| 9 | https://github.com/cpp-best-practices/cmake_template | `Rust` / `C#` | C++ header `#include` graph, stdlib headers NOT flagged as external | [ ] Pending | |
| 10 | https://github.com/joaotavora/hello-world-2000 | `Rust` | Minimal C++ CMake import & smart targets | [ ] Pending | |

### E. Go & Java (REST APIs / Microservices)

| # | Project / Path | Target to Try | What to Check | Status | Notes |
| --- | --- | --- | --- | --- | --- |
| 11 | https://github.com/restuwahyu13/go-rest-api | `Rust` | `go.mod` parsing, Gin detection, internal Go package graph | [ ] Pending | |
| 12 | https://github.com/sgulics/go-chi-example | `Rust` | Chi router detection, Go→Rust dependency mapping | [ ] Pending | |
| 13 | https://github.com/bezkoder/spring-boot-3-rest-api-example | `Kotlin` / `Go` | Java/Spring Boot detection, validation tests, phased roadmap | [ ] Pending | |
| 14 | https://github.com/khoubyari/spring-boot-rest-example | `Kotlin` | Larger Java REST layout, blast radius readability | [ ] Pending | |

### Issue / Feedback Log

| Repo # | Module (M1/M2/M3/M4) | Issue / Suggestion | Reported By | Fixed? |
| --- | --- | --- | --- | --- |
| _example_ | _M1_ | _Replace with any noisy edge, missing framework, or UI bug_ | _name_ | [ ] |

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

Optional environment variables (never commit real keys to GitHub):
- `GEMINI_API_KEY` (on M2) — enables the optional Gemini executive migration summary (`llm_enhanced: true`); deterministic fallback runs automatically when unset.
- `GITHUB_TOKEN` (on M2) — raises GitHub REST API rate limits for live dependency metadata lookups.
