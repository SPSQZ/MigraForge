# MigraForge

**Don’t just migrate your software. Experiment with its possible futures before choosing one.**

MigraForge (Migration Experiment) is an evidence-driven software migration laboratory that lets developers evaluate target languages, frameworks, libraries, and migration strategies in isolated environments before committing to a full rewrite.

> **Status:** Early setup / hackathon MVP in progress.

## Overview

Software migration is expensive, time-consuming, and risky. Instead of relying on guesswork or generic benchmarks, MigraForge analyzes your existing codebase, generates candidate implementations for target technologies, executes them in isolated sandboxes, validates functional equivalence, and compares real performance metrics alongside migration effort and risk.

## Core Capabilities

| Capability | Question Answered |
| --- | --- |
| **Selective Migration** | What should be migrated? |
| **Migration Blast Radius** | What could break? |
| **Dependency Replacement Engine** | Which libraries can replace existing dependencies? |
| **Migration Simulator** | Can the migration actually work? |
| **Multi-Target Comparison** | Which target technology performs better? |
| **Migration ROI Analyzer** | Is the migration worth the effort? |

## Workflow

1. **Import** — Load a GitHub repository or local codebase.
2. **Analyze** — Detect languages, parse ASTs, and extract dependencies.
3. **Scope** — Select functions, files, or modules and compute blast radius.
4. **Replace** — Discover, verify, and rank replacement libraries for target languages.
5. **Experiment** — Generate migrated code, build, validate, and benchmark candidates in isolation.
6. **Compare** — Normalize measurements across targets.
7. **Decide** — Review ROI analysis, recommendations, migrated code, logs, and Git patches.

## Planned MVP Scope

- **Source language:** Python
- **Target languages:** Rust and Go
- **Scope:** Functions, files, and small modules (keeping unselected code intact)
- **Interoperability:** Supported bindings or subprocess interfaces
- **Execution:** CPU-based isolated Docker sandboxes with resource/time limits
- **Outputs:** Migrated source code, build/test logs, comparison charts, ROI report, and Git patches

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, React Flow, Recharts, Monaco Editor
- **Backend:** Python, FastAPI, Pydantic
- **Analysis:** Tree-sitter, Python AST, NetworkX
- **AI / Orchestration:** PydanticAI, configurable LLM APIs or local LLMs
- **Execution & Testing:** Docker, psutil, pytest, native language test runners
- **Storage & Updates:** SQLite / PostgreSQL, Server-Sent Events (SSE)

## License

This project is licensed under the [MIT License](LICENSE).
