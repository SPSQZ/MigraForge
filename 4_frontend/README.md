# Frontend & Product Integration

**Owner:** Member 4  
**Core Areas:** UI/UX, Visualization, API Integration & Demo

This module provides the standalone web interface for importing repositories, configuring migration experiments, inspecting blast radius and diffs, and viewing comparison and ROI reports.

## Responsibilities

- Repository import forms (GitHub URL / local upload)
- Interactive file explorer and migration scope / target-language selector
- Dependency graph and blast radius viewer
- Dependency replacement dashboard (candidates and compatibility)
- Experiment controls with live SSE progress updates and build/test log console
- Original vs. migrated code diff viewer
- Multi-target comparison charts and ROI recommendation dashboard
- Export interface for migrated code, reports, and Git patches
- Integration with the three backend modules and end-to-end demo flow

## Inputs & Outputs

- **Input:** REST APIs, SSE streams, and structured JSON results from Members 1–3
- **Output:** Web application and demo-ready user workflow

## Suggested Stack

React, TypeScript, Vite, Tailwind CSS, React Flow, Monaco Editor, Recharts, SSE

---

Feel free to structure the internals of this folder however works best for you.
