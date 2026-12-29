# Frontend & Product Integration

**Owner:** Member 4  
**Style:** Refractive Liquid Glass with fluid Light / Dark theme switching (white, black, red, orange, blue + teal-green active accent).

Standalone React + TypeScript + Vite + Tailwind CSS web app connected to **M1 (`8001`)**, **M2 (`8002`)**, and **M3 (`8003`)**.

## Run locally

```powershell
cd 4_frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Or launch all 3 backends + frontend together from the repo root:

```powershell
.\start_all.ps1 -WithFrontend
```

## Optional environment variables

Copy `.env.example` to `.env` to override backend URLs:

```env
VITE_M1_URL=http://127.0.0.1:8001
VITE_M2_URL=http://127.0.0.1:8002
VITE_M3_URL=http://127.0.0.1:8003
```

## Workflow Views

1. **Import & Scope** (M1) — GitHub URL / local repo path, symbol selector, target chips, or one-click **Load Synthetic Demo**.
2. **Blast Radius** (M1) — Interactive React Flow dependency graph and risk summary.
3. **Dependencies** (M2) — Extracted operations, Live APIs & Sandbox Test toggles, ranked Rust/Go mappings, and `Cargo.toml` / `go.mod` viewer.
4. **Experiments** (M3) — Parallel Python / Rust / Go status cards, live SSE stream console, past runs, and `.zip` export (plus synthetic trace replay when Docker isn't running).
5. **Compare & ROI** (M2) — Runtime & ROI Recharts graphs, priority preset tabs, optional cost assumptions, *"Retain Python"* support, and JSON report download.
