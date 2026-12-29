export type ThemeMode = "light" | "dark";
export type TabId = "import" | "blast" | "compat" | "plan" | "tests_roi" | "lab";
export type ProvenanceMode = "live" | "estimated" | "synthetic" | "offline";
export type PriorityPreset = "balanced" | "performance_first" | "low_risk" | "cost_saving";

export interface ServiceStatus {
  m1: boolean;
  m2: boolean;
  m3: boolean;
  m2SandboxMode?: string;
  m3Backend?: string;
}

export interface FunctionInfo {
  name: string;
  args: string[];
  returns?: string | null;
  start_line: number;
  end_line: number;
  calls: string[];
}

export interface ClassInfo {
  name: string;
  bases: string[];
  methods: FunctionInfo[];
  start_line: number;
  end_line: number;
}

export interface FileAnalysis {
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
  imports: string[];
  external_dependencies: string[];
  functions: FunctionInfo[];
  classes: ClassInfo[];
  platform_flags?: string[];
  defined_symbols?: string[];
  namespace?: string | null;
}

export interface ManifestSummary {
  path: string;
  ecosystem: string;
  kind: string;
  dependencies: Record<string, string>;
  metadata: Record<string, unknown>;
}

export interface GraphNode {
  id: string;
  label: string;
  node_type: "file" | "external";
  language?: string | null;
}

export interface GraphEdge {
  source: string;
  target: string;
  relation: string;
}

export interface DependencyGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface RepositoryAnalysis {
  repo_id: string;
  source: string;
  total_files: number;
  languages: Record<string, number>;
  files: FileAnalysis[];
  external_dependencies: string[];
  dependency_graph: DependencyGraph;
  primary_language?: string;
  frameworks?: string[];
  role?: string;
  manifests?: ManifestSummary[];
  platform_flags?: string[];
}

export interface BlastRadiusReport {
  repo_id: string;
  selected_paths: string[];
  direct_dependents: string[];
  indirect_dependents: string[];
  affected_dependencies: string[];
  affected_interfaces: string[];
  risk_level: "Low" | "Medium" | "High";
  risk_score: number;
  summary: string;
}

export interface ScopeResponse {
  scope_id: string;
  repo_id: string;
  revision: string;
  path: string;
  selected_paths: string[];
  symbol?: string | null;
  signature?: string | null;
  source_code: string;
  imports: string[];
  extracted_dependencies: string[];
  affected_callers: string[];
  affected_tests: string[];
  files: Array<{ path: string; content: string }>;
  primary_language?: string;
  frameworks?: string[];
  role?: string;
  platform_flags?: string[];
  blast_radius_risk: "low" | "medium" | "high";
  blast_radius?: BlastRadiusReport | null;
}

export interface TargetRecommendation {
  id: string;
  label: string;
  category: string;
  fit: "best" | "good" | "moderate" | "poor";
  effort_hint: "low" | "medium" | "high";
  perf_gain: string;
  maintainability_gain: string;
  portability_gain: string;
  reason: string;
  warnings: string[];
}

export interface TargetsResponse {
  primary_language: string;
  frameworks: string[];
  role: string;
  recommendations: TargetRecommendation[];
  verification_mode: "sandbox_optional" | "intelligence_only";
  verification_note: string;
}

export interface IntelligenceBlocker {
  id: string;
  title: string;
  severity: "high" | "medium" | "low";
  files: string[];
  detail: string;
  mitigation: string;
}

export interface TransitionDepMapping {
  source_dependency: string;
  replacement: string;
  effort: "low" | "medium" | "high";
  status: "mapped" | "compatible" | "review" | "gap";
  note: string;
}

export interface MigrationPhase {
  phase: number;
  title: string;
  risk: "low" | "medium" | "high";
  hours_min: number;
  hours_max: number;
  files: string[];
  rationale: string;
  tasks: string[];
  rollback: string;
}

export interface ValidationCase {
  id: string;
  category: string;
  file: string;
  symbol: string | null;
  description: string;
  expected: string;
  priority: "must" | "should";
}

export interface IntelligenceReport {
  data_origin: "estimated_from_static_signals";
  source_language: string;
  target: string;
  frameworks: string[];
  role: string;
  selected_paths: string[];
  total_loc: number;
  has_existing_tests: boolean;
  target_fit: "best" | "good" | "moderate" | "poor";
  target_recommendations: TargetRecommendation[];
  verification_mode: "sandbox_optional" | "intelligence_only";
  verification_note: string;
  compatibility_score: number;
  compatibility_rating: "high" | "medium" | "low";
  blockers: IntelligenceBlocker[];
  dependency_mappings: TransitionDepMapping[];
  phases: MigrationPhase[];
  markdown_plan: string;
  validation_cases: ValidationCase[];
  starter_test_file: {
    filename: string;
    content: string;
  };
  roi_estimate: {
    data_origin: string;
    priority_preset: PriorityPreset;
    recommend_keep_current: boolean;
    headline: string;
    explanation: string;
    target_roi_score: number;
    keep_current_score: number;
    category_scores: Record<string, number>;
    hours_min: number;
    hours_max: number;
    days_min: number;
    days_max: number;
    directional_impact: {
      performance: string;
      maintainability: string;
      portability: string;
    };
    estimated_migration_cost_usd: number | null;
    estimated_payback_months: number | null;
    llm_enhanced: boolean;
    disclaimer: string;
  };
}

export interface ProgressEvent {
  run_id: string;
  target: string;
  stage: string;
  attempt: number;
  status: "running" | "passed" | "failed" | "skipped";
  message: string;
}

export interface StoredRunResult {
  schema_version: number;
  source: "synthetic" | "live";
  run_id: string;
  scope_id: string;
  workload_id: string;
  expected_tests: number;
  results: Array<{
    target: string;
    build_ok: boolean;
    passed: number;
    total: number;
    runtime_ms: number[];
    peak_ram_mb: number | null;
    cpu_pct: number | null;
  }>;
}
