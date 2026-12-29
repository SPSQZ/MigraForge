import type {
  IntelligenceReport,
  PriorityPreset,
  ProgressEvent,
  RepositoryAnalysis,
  ScopeResponse,
  ServiceStatus,
  StoredRunResult,
  TargetsResponse,
} from "../types";

export const M1_URL = (import.meta.env.VITE_M1_URL || "http://127.0.0.1:8001").replace(/\/$/, "");
export const M2_URL = (import.meta.env.VITE_M2_URL || "http://127.0.0.1:8002").replace(/\/$/, "");
export const M3_URL = (import.meta.env.VITE_M3_URL || "http://127.0.0.1:8003").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) {
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // Keep status text.
    }
    throw new ApiError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export async function checkAllServices(): Promise<ServiceStatus> {
  const ping = async (url: string) => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 1800);
    try {
      const r = await fetch(`${url}/health`, { signal: controller.signal });
      if (!r.ok) return null;
      return await r.json();
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  };
  const [m1, m2, m3] = await Promise.all([ping(M1_URL), ping(M2_URL), ping(M3_URL)]);
  return {
    m1: Boolean(m1),
    m2: Boolean(m2),
    m3: Boolean(m3),
    m2SandboxMode: m2?.sandbox_mode,
    m3Backend: m3?.sandbox_backend,
  };
}

export async function analyzeRepository(source: string): Promise<{
  repo_id: string;
  revision: string;
  analysis: RepositoryAnalysis;
}> {
  return fetchJson(`${M1_URL}/repositories`, {
    method: "POST",
    body: JSON.stringify({ source }),
  });
}

export async function createScope(payload: {
  repo_id: string;
  paths: string[];
  symbol?: string | null;
  target_languages: string[];
}): Promise<ScopeResponse> {
  return fetchJson(`${M1_URL}/scopes`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export interface CostInput {
  monthly_infra_cost_usd?: number | null;
  migrated_component_infra_share?: number;
  engineering_hourly_rate_usd?: number;
}

export async function fetchSmartTargets(payload: {
  primary_language: string;
  frameworks: string[];
  role: string;
  platform_flags: string[];
  selected_paths: string[];
}): Promise<TargetsResponse> {
  return fetchJson(`${M2_URL}/intelligence/targets`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function runIntelligenceAnalysis(payload: {
  analysis: RepositoryAnalysis;
  selected_paths: string[];
  target: string;
  priority_preset: PriorityPreset;
  cost_assumptions?: CostInput | null;
}): Promise<IntelligenceReport> {
  return fetchJson(`${M2_URL}/intelligence/analyze`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function startOptionalSandbox(payload: {
  scope_id: string;
  mapping_ids: string[];
  repair_budget: number;
  timeout_s: number;
}): Promise<{ run_id: string; source: "live" | "synthetic" }> {
  return fetchJson(`${M3_URL}/experiments`, {
    method: "POST",
    body: JSON.stringify({ ...payload, source: "synthetic", warmup: 0, repetitions: 1 }),
  });
}

export interface LabSample {
  id: string;
  title: string;
  description: string;
  suite_id: string | null;
  supports_repair_preview: boolean;
  default_dependency_mapping: Record<string, string>;
  files: Array<{ path: string; content: string }>;
}

export interface SuitePreview {
  suite_id: string;
  workload_id: string;
  source: "synthetic" | "live";
  expected_tests: number;
  tolerance: number;
  error_mapping: Record<string, string>;
  cases: Array<{
    case_id: string;
    inputs: Record<string, unknown>;
    expected: number | Record<string, string>;
  }>;
}

export interface RepairPreview {
  target_file: string;
  issue: string;
  guard_applied: boolean;
  attempt_0_code: string;
  attempt_1_code: string;
  resolution: string;
}

export interface PrototypeResult {
  prototype_id: string;
  target: "rust" | "go";
  mode: string;
  interop_strategy: string;
  generated_files: Array<{
    path: string;
    language: string;
    content: string;
    role: string;
  }>;
  git_patch: string;
  artifact_zip_url?: string;
  repair_preview?: RepairPreview | null;
  suite_preview?: SuitePreview | null;
  warnings: string[];
}

export interface RunSummary {
  run_id: string;
  scope_id: string;
  source: string;
  status: string;
  created_at: string;
}

export interface RunDetail {
  schema_version?: number;
  run_id: string;
  scope_id: string;
  source: string;
  status: string;
  workload_id?: string;
  suite_id?: string;
  expected_tests?: number;
  tolerance?: number;
  versions?: Record<string, string>;
  limits?: Record<string, unknown>;
  timing_scope?: string;
  build_time_ms?: Record<string, number>;
  repair_attempts?: Record<string, number>;
  mappings?: Array<{
    mapping_id: string;
    target: string;
    package?: string | null;
    compatibility?: string;
    error?: string | null;
  }>;
  baseline_ok?: boolean;
  error?: string;
}

export async function generatePrototype(payload: {
  target: "rust" | "go";
  files: Array<{ path: string; content: string }>;
  dependency_mapping?: Record<string, string>;
  deterministic?: boolean;
  sample_id?: string | null;
  guard_lengths?: boolean;
}): Promise<PrototypeResult> {
  return fetchJson(`${M3_URL}/prototype/generate`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchLabSamples(): Promise<LabSample[]> {
  return fetchJson(`${M3_URL}/samples`);
}

export async function fetchSuiteDefinition(suiteId: string): Promise<SuitePreview> {
  return fetchJson(`${M3_URL}/runner/suites/${encodeURIComponent(suiteId)}`);
}

export async function fetchStoredRuns(): Promise<RunSummary[]> {
  return fetchJson(`${M3_URL}/runs`);
}

export async function fetchRunDetail(runId: string): Promise<RunDetail> {
  return fetchJson(`${M3_URL}/experiments/${encodeURIComponent(runId)}/detail`);
}

export function getRunExportUrl(runId: string): string {
  return `${M3_URL}/experiments/${encodeURIComponent(runId)}/export`;
}

export function getPrototypeExportUrl(protoId: string): string {
  return `${M3_URL}/prototype/${encodeURIComponent(protoId)}/export`;
}

export async function fetchRunResult(runId: string): Promise<StoredRunResult> {
  return fetchJson(`${M3_URL}/experiments/${encodeURIComponent(runId)}`);
}

export function subscribeExperimentEvents(
  runId: string,
  onEvent: (event: ProgressEvent) => void,
  onDone: () => void,
): () => void {
  const es = new EventSource(`${M3_URL}/experiments/${encodeURIComponent(runId)}/events`);
  es.onmessage = (msg) => {
    try {
      const ev = JSON.parse(msg.data) as ProgressEvent;
      onEvent(ev);
      if (ev.stage === "done" || ev.stage === "error") {
        es.close();
        onDone();
      }
    } catch {
      es.close();
      onDone();
    }
  };
  es.onerror = () => {
    es.close();
    onDone();
  };
  return () => es.close();
}
