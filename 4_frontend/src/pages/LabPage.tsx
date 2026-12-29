import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Archive,
  Check,
  Code2,
  Copy,
  Download,
  FileDiff,
  FlaskConical,
  History,
  Play,
  RefreshCw,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import {
  fetchLabSamples,
  fetchRunDetail,
  fetchRunResult,
  fetchStoredRuns,
  fetchSuiteDefinition,
  getPrototypeExportUrl,
  getRunExportUrl,
  type LabSample,
  type PrototypeResult,
  type RunDetail,
  type RunSummary,
  type SuitePreview,
} from "../api/clients";
import type {
  IntelligenceReport,
  ProgressEvent,
  ScopeResponse,
  StoredRunResult,
} from "../types";
import { GlassBadge, GlassButton, GlassCard, GlassToggle } from "../components/Glass";

type LabSourceMode = "scope" | "sample";
type CodeViewMode = "split" | "files" | "patch";

function extractRepairWindow(code: string): string {
  const lines = code.split("\n");
  const idx = lines.findIndex(
    (l) => l.includes("let (x, w) = extract_args(") || l.includes("x, w :="),
  );
  if (idx >= 0) return lines.slice(idx, idx + 12).join("\n");
  return lines.slice(-14).join("\n");
}

export function LabPage({
  scope,
  intel,
  m3Online,
  m3Backend,
  sandboxEvents,
  sandboxRunning,
  onRunOptionalSandbox,
  prototype,
  prototypeLoading,
  onGenerateCustomPrototype,
  onNotify,
}: {
  scope: ScopeResponse | null;
  intel: IntelligenceReport | null;
  m3Online: boolean;
  m3Backend?: string;
  sandboxEvents: ProgressEvent[];
  sandboxRunning: boolean;
  onRunOptionalSandbox: () => void;
  prototype: PrototypeResult | null;
  prototypeLoading: boolean;
  onGenerateCustomPrototype: (payload: {
    target: "rust" | "go";
    files: Array<{ path: string; content: string }>;
    dependency_mapping?: Record<string, string>;
    sample_id?: string | null;
    guard_lengths?: boolean;
  }) => Promise<void>;
  onNotify: (tone: "orange" | "red" | "blue" | "pass", text: string) => void;
}) {
  const scopeIsPythonSlice = useMemo(() => {
    if (!scope || scope.files.length === 0 || scope.files.length > 3) return false;
    return scope.files.every((f) => f.path.toLowerCase().endsWith(".py"));
  }, [scope]);

  const [samples, setSamples] = useState<LabSample[]>([]);
  const [sourceMode, setSourceMode] = useState<LabSourceMode>(
    scopeIsPythonSlice ? "scope" : "sample",
  );
  const [selectedSampleId, setSelectedSampleId] = useState<string>("calc-pure-python");
  const [target, setTarget] = useState<"rust" | "go">(
    intel?.target.toLowerCase().includes("go") ? "go" : "rust",
  );
  const [guardLengths, setGuardLengths] = useState(true);
  const [editableCode, setEditableCode] = useState("");
  const [editablePath, setEditablePath] = useState("calc.py");

  const [codeView, setCodeView] = useState<CodeViewMode>("split");
  const [activeFileIdx, setActiveFileIdx] = useState(0);
  const [copiedPatch, setCopiedPatch] = useState(false);

  const [suiteDef, setSuiteDef] = useState<SuitePreview | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [runResult, setRunResult] = useState<StoredRunResult | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const activeSample = useMemo(
    () => samples.find((s) => s.id === selectedSampleId) ?? samples[0] ?? null,
    [samples, selectedSampleId],
  );

  // Switch default source to scope automatically when user loads a 1-3 Python file scope.
  useEffect(() => {
    if (scopeIsPythonSlice) {
      setSourceMode("scope");
    }
  }, [scopeIsPythonSlice]);

  // Keep editable scratch/sample code synced when choosing a built-in fixture.
  useEffect(() => {
    if (activeSample && sourceMode === "sample") {
      setEditablePath(activeSample.files[0]?.path ?? "calc.py");
      setEditableCode(activeSample.files[0]?.content ?? "");
    }
  }, [activeSample, sourceMode]);

  const loadRuns = useCallback(async () => {
    if (!m3Online) return;
    setLoadingRuns(true);
    try {
      const list = await fetchStoredRuns();
      setRuns(list);
      if (list.length > 0 && !selectedRunId) {
        setSelectedRunId(list[0].run_id);
      }
    } catch {
      // Non-fatal if engine temporarily unreachable.
    } finally {
      setLoadingRuns(false);
    }
  }, [m3Online, selectedRunId]);

  useEffect(() => {
    if (!m3Online) return;
    fetchLabSamples()
      .then((list) => {
        setSamples(list);
        if (list.length > 0 && !list.some((s) => s.id === selectedSampleId)) {
          setSelectedSampleId(list[0].id);
        }
      })
      .catch(() => {});
    fetchSuiteDefinition("dot-v1")
      .then(setSuiteDef)
      .catch(() => {});
    loadRuns();
  }, [m3Online, loadRuns, selectedSampleId]);

  // Refresh run list automatically once a Docker run finishes.
  useEffect(() => {
    if (!sandboxRunning && sandboxEvents.length > 0) {
      const last = sandboxEvents[sandboxEvents.length - 1];
      if (last.stage === "done" || last.stage === "error") {
        loadRuns();
        setSelectedRunId(last.run_id);
      }
    }
  }, [sandboxRunning, sandboxEvents, loadRuns]);

  useEffect(() => {
    if (!selectedRunId || !m3Online) {
      setRunDetail(null);
      setRunResult(null);
      return;
    }
    setLoadingDetail(true);
    Promise.allSettled([fetchRunDetail(selectedRunId), fetchRunResult(selectedRunId)])
      .then(([det, res]) => {
        setRunDetail(det.status === "fulfilled" ? det.value : null);
        setRunResult(res.status === "fulfilled" ? res.value : null);
      })
      .finally(() => setLoadingDetail(false));
  }, [selectedRunId, m3Online]);

  useEffect(() => {
    setActiveFileIdx(0);
  }, [prototype?.prototype_id]);

  const handleGenerate = async () => {
    if (sourceMode === "scope" && scopeIsPythonSlice && scope) {
      const depMap: Record<string, string> = {};
      if (intel) {
        for (const m of intel.dependency_mappings) {
          if (m.status === "mapped") depMap[m.source_dependency] = m.replacement.split(" ")[0];
        }
      }
      await onGenerateCustomPrototype({
        target,
        files: scope.files.slice(0, 3),
        dependency_mapping: depMap,
        sample_id: null,
        guard_lengths: guardLengths,
      });
      return;
    }

    if (!editableCode.trim()) {
      onNotify("orange", "Enter Python source or pick a built-in fixture first.");
      return;
    }
    await onGenerateCustomPrototype({
      target,
      files: [{ path: editablePath || "calc.py", content: editableCode }],
      dependency_mapping: activeSample?.default_dependency_mapping ?? {},
      sample_id:
        activeSample && editableCode.trim() === (activeSample.files[0]?.content ?? "").trim()
          ? activeSample.id
          : null,
      guard_lengths: guardLengths,
    });
  };

  const originalSourceForDiff =
    sourceMode === "scope" && scopeIsPythonSlice && scope
      ? scope.files.map((f) => `# --- ${f.path} ---\n${f.content}`).join("\n\n")
      : editableCode;

  const primaryGeneratedFile = useMemo(() => {
    if (!prototype) return null;
    return (
      prototype.generated_files.find((f) => f.role === "migrated") ??
      prototype.generated_files[0] ??
      null
    );
  }, [prototype]);

  const currentFile =
    prototype?.generated_files[activeFileIdx] ?? prototype?.generated_files[0] ?? null;

  const copyPatch = () => {
    if (!prototype?.git_patch) return;
    navigator.clipboard.writeText(prototype.git_patch).catch(() => {});
    setCopiedPatch(true);
    window.setTimeout(() => setCopiedPatch(false), 1500);
  };

  const downloadPatch = () => {
    if (!prototype?.git_patch) return;
    const blob = new Blob([prototype.git_patch], { type: "text/x-diff" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${prototype.prototype_id}.patch`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const effectiveSuite = prototype?.suite_preview ?? suiteDef;
  const repairPreview = prototype?.repair_preview ?? null;

  return (
    <div className="space-y-6">
      {/* Header card */}
      <GlassCard className="p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <GlassBadge tone="orange">
              <FlaskConical size={12} /> Prototype &amp; Execution Lab
            </GlassBadge>
            <GlassBadge tone={m3Online ? "pass" : "red"}>
              {m3Online ? "Engine online" : "Engine offline"}
            </GlassBadge>
            {m3Backend ? <GlassBadge tone="blue">backend: {m3Backend}</GlassBadge> : null}
            <GlassBadge tone="blue">Zero-Docker Prototype Ready</GlassBadge>
          </div>
          <h2 className="text-2xl font-extrabold tracking-tight">
            Code Prototype, Interop Bridge, Repair &amp; Export
          </h2>
          <p className="text-xs text-[var(--ink-muted)] max-w-2xl">
            Works even when analyzing a C#/C++/JS repo: run your active Python slice or load a
            built-in fixture to generate starter Rust/Go code, subprocess interop, a downloadable{" "}
            <code>changes.patch</code> &amp; <code>.zip</code> bundle without Docker.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <GlassButton
            variant="primary"
            onClick={handleGenerate}
            disabled={!m3Online || prototypeLoading}
          >
            <Code2 size={15} />
            {prototypeLoading ? "Generating..." : "Generate Prototype"}
          </GlassButton>
          {prototype ? (
            <a
              href={getPrototypeExportUrl(prototype.prototype_id)}
              className="glass-btn glass-btn-secondary"
              download={`${prototype.prototype_id}.zip`}
            >
              <span className="relative z-10 inline-flex items-center gap-2">
                <Archive size={15} />
                Export .zip
              </span>
            </a>
          ) : null}
        </div>
      </GlassCard>

      {/* Source selector + Target controls */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <GlassCard className="lg:col-span-5 p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-bold text-sm uppercase tracking-wider text-[var(--ink-soft)]">
              1. Source Input
            </h3>
            <div className="flex gap-1.5">
              <button
                type="button"
                onClick={() => setSourceMode("scope")}
                disabled={!scopeIsPythonSlice}
                title={
                  scopeIsPythonSlice
                    ? "Use your active 1–3 Python file scope"
                    : "Active scope must be 1–3 pure Python files"
                }
                className={`glass-badge cursor-pointer ${
                  sourceMode === "scope" ? "glass-badge-orange" : "glass-badge-blue opacity-70"
                } ${!scopeIsPythonSlice ? "opacity-40 cursor-not-allowed" : ""}`}
              >
                Active Slice
              </button>
              <button
                type="button"
                onClick={() => setSourceMode("sample")}
                className={`glass-badge cursor-pointer ${
                  sourceMode === "sample" ? "glass-badge-orange" : "glass-badge-blue opacity-70"
                }`}
              >
                Built-in Fixture
              </button>
            </div>
          </div>

          {sourceMode === "scope" && scopeIsPythonSlice && scope ? (
            <div className="glass-pane p-3.5 space-y-2 text-xs">
              <div className="font-semibold text-[var(--ink)]">
                Using active scope: <code>{scope.scope_id}</code>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {scope.files.map((f) => (
                  <GlassBadge key={f.path} tone="blue">
                    {f.path}
                  </GlassBadge>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              {!scopeIsPythonSlice && scope ? (
                <p className="text-xs text-[var(--ink-soft)]">
                  Active repo scope is{" "}
                  <strong>{scope.primary_language || "non-Python"}</strong> ({scope.files.length}{" "}
                  file{scope.files.length === 1 ? "" : "s"}), so a built-in Python sample is loaded
                  below so you can test the migration engine right away.
                </p>
              ) : null}
              <div className="flex flex-col gap-2">
                {samples.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => {
                      setSelectedSampleId(s.id);
                      setEditablePath(s.files[0]?.path ?? "calc.py");
                      setEditableCode(s.files[0]?.content ?? "");
                    }}
                    className={`glass-capsule text-left px-3.5 py-2.5 transition ${
                      selectedSampleId === s.id
                        ? "!border-orange-400/70 ring-1 ring-orange-400/35"
                        : "hover:translate-x-0.5"
                    }`}
                  >
                    <div className="text-xs font-bold text-[var(--ink)]">{s.title}</div>
                    <div className="text-[11px] text-[var(--ink-soft)] mt-0.5">
                      {s.description}
                    </div>
                  </button>
                ))}
              </div>
              <div className="space-y-1">
                <div className="flex items-center justify-between text-[11px] text-[var(--ink-soft)]">
                  <span>Source file (editable for pure numeric Python)</span>
                  <code>{editablePath}</code>
                </div>
                <textarea
                  value={editableCode}
                  onChange={(e) => setEditableCode(e.target.value)}
                  rows={7}
                  spellCheck={false}
                  className="code-surface w-full p-3 text-xs outline-none resize-y"
                />
              </div>
            </div>
          )}

          <div className="pt-2 border-t border-[var(--glass-edge-outer)] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[var(--ink-soft)]">Target:</span>
              {(["rust", "go"] as const).map((lang) => (
                <button
                  key={lang}
                  type="button"
                  onClick={() => setTarget(lang)}
                  className={`glass-badge cursor-pointer uppercase ${
                    target === lang ? "glass-badge-orange" : "glass-badge-blue opacity-70"
                  }`}
                >
                  {lang}
                </button>
              ))}
            </div>
            {(selectedSampleId === "dot-v1-numpy" && sourceMode === "sample") ||
            repairPreview ? (
              <GlassToggle
                checked={guardLengths}
                onChange={setGuardLengths}
                label="Apply length-guard repair"
              />
            ) : null}
          </div>
        </GlassCard>

        {/* Diff / Files / Patch Inspector */}
        <GlassCard className="lg:col-span-7 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileDiff size={16} className="text-[var(--accent-orange)]" />
              <h3 className="font-bold text-sm uppercase tracking-wider text-[var(--ink-soft)]">
                2. Generated Code, Interop &amp; Patch
              </h3>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: "split", label: "Side-by-Side" },
                  { id: "files", label: "All Files" },
                  { id: "patch", label: "Unified Patch" },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setCodeView(m.id)}
                  className={`glass-badge cursor-pointer ${
                    codeView === m.id ? "glass-badge-orange" : "glass-badge-blue opacity-75"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>

          {!prototype ? (
            <div className="glass-pane p-10 text-center space-y-2">
              <Code2 size={24} className="mx-auto text-[var(--accent-blue)] opacity-80" />
              <div className="text-sm font-semibold">No prototype generated yet</div>
              <p className="text-xs text-[var(--ink-muted)] max-w-md mx-auto">
                Click <strong>Generate Prototype</strong> to produce migrated{" "}
                <strong className="uppercase">{target}</strong> code,{" "}
                <code>interop_bridge.py</code>, package manifest, and a unified{" "}
                <code>changes.patch</code> in an isolated copy.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <GlassBadge tone="pass">{prototype.mode}</GlassBadge>
                  <GlassBadge tone="blue">{prototype.interop_strategy} interop</GlassBadge>
                  <GlassBadge tone="orange">{prototype.prototype_id}</GlassBadge>
                </div>
                <div className="flex gap-1.5">
                  <GlassButton variant="secondary" onClick={copyPatch} className="!py-1 !text-xs">
                    {copiedPatch ? <Check size={12} /> : <Copy size={12} />}
                    {copiedPatch ? "Copied" : "Copy Patch"}
                  </GlassButton>
                  <GlassButton
                    variant="secondary"
                    onClick={downloadPatch}
                    className="!py-1 !text-xs"
                  >
                    <Download size={12} />
                    changes.patch
                  </GlassButton>
                </div>
              </div>

              {codeView === "split" ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <div className="text-[11px] font-semibold text-[var(--ink-soft)]">
                      Original Python ({sourceMode === "scope" ? "active slice" : editablePath})
                    </div>
                    <pre className="code-surface p-3 text-[11px] leading-relaxed overflow-auto max-h-80">
                      {originalSourceForDiff}
                    </pre>
                  </div>
                  <div className="space-y-1">
                    <div className="text-[11px] font-semibold text-[var(--ink-soft)]">
                      Generated {prototype.target.toUpperCase()} ({primaryGeneratedFile?.path})
                    </div>
                    <pre className="code-surface p-3 text-[11px] leading-relaxed overflow-auto max-h-80">
                      {primaryGeneratedFile?.content}
                    </pre>
                  </div>
                </div>
              ) : codeView === "files" ? (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-1.5">
                    {prototype.generated_files.map((f, i) => (
                      <button
                        key={f.path}
                        type="button"
                        onClick={() => setActiveFileIdx(i)}
                        className={`glass-badge cursor-pointer ${
                          i === activeFileIdx
                            ? "glass-badge-orange"
                            : "glass-badge-blue opacity-75"
                        }`}
                      >
                        {f.path}
                        {f.role === "interop" ? " · bridge" : ""}
                      </button>
                    ))}
                  </div>
                  {currentFile ? (
                    <div className="space-y-1.5">
                      {currentFile.role === "interop" ? (
                        <div className="text-[11px] text-[var(--ink-muted)]">
                          Generated Python JSON-lines subprocess bridge wrapping the compiled{" "}
                          {prototype.target} binary so callers keep a clean Python API.
                        </div>
                      ) : null}
                      <pre className="code-surface p-3 text-[11px] leading-relaxed overflow-auto max-h-80">
                        {currentFile.content}
                      </pre>
                    </div>
                  ) : null}
                </div>
              ) : (
                <pre className="code-surface p-3 text-[11px] leading-relaxed overflow-auto max-h-80">
                  {prototype.git_patch.split("\n").map((line, i) => (
                    <div
                      key={i}
                      className={
                        line.startsWith("+") && !line.startsWith("+++")
                          ? "text-emerald-400"
                          : line.startsWith("-") && !line.startsWith("---")
                            ? "text-rose-400"
                            : line.startsWith("@@") || line.startsWith("diff --git")
                              ? "text-sky-400 font-semibold"
                              : ""
                      }
                    >
                      {line || " "}
                    </div>
                  ))}
                </pre>
              )}

              {prototype.warnings.length > 0 ? (
                <div className="glass-pane px-3 py-2 text-[11px] text-[var(--ink-muted)]">
                  {prototype.warnings.join(" · ")}
                </div>
              ) : null}
            </div>
          )}
        </GlassCard>
      </div>

      {/* Bounded Repair Loop & Compatibility Suite Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <GlassCard className="lg:col-span-6 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck size={16} className="text-[var(--accent-blue)]" />
              <h3 className="font-bold text-sm uppercase tracking-wider text-[var(--ink-soft)]">
                3. Compatibility Suite ({effectiveSuite?.suite_id ?? "dot-v1"})
              </h3>
            </div>
            {effectiveSuite ? (
              <GlassBadge tone="orange">
                {effectiveSuite.expected_tests} tests · tol {effectiveSuite.tolerance}
              </GlassBadge>
            ) : null}
          </div>

          {effectiveSuite ? (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {effectiveSuite.cases.map((c) => {
                  const errText =
                    typeof c.expected === "object" && c.expected !== null
                      ? c.expected.error
                      : null;
                  return (
                    <div key={c.case_id} className="glass-pane p-2.5 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold">{c.case_id}</span>
                        <GlassBadge tone={errText !== null ? "red" : "pass"}>
                          {errText !== null ? `error: ${errText}` : String(c.expected)}
                        </GlassBadge>
                      </div>
                      <code className="block text-[10px] text-[var(--ink-soft)] truncate">
                        {JSON.stringify(c.inputs)}
                      </code>
                    </div>
                  );
                })}
              </div>
              {Object.entries(effectiveSuite.error_mapping).map(([k, v]) => (
                <div key={k} className="glass-pane px-3 py-2 text-[11px] text-[var(--ink-muted)]">
                  <strong>{k}:</strong> {v}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-[var(--ink-muted)]">
              Connect M3 on port 8003 to inspect the read-only compatibility suite definition.
            </p>
          )}
        </GlassCard>

        <GlassCard className="lg:col-span-6 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Wrench size={16} className="text-[var(--accent-orange)]" />
              <h3 className="font-bold text-sm uppercase tracking-wider text-[var(--ink-soft)]">
                4. Bounded Repair Loop Preview
              </h3>
            </div>
            <GlassBadge tone={repairPreview?.guard_applied ? "pass" : "orange"}>
              {repairPreview
                ? repairPreview.guard_applied
                  ? "Attempt 1 · Guard Active"
                  : "Attempt 0 · Unguarded"
                : "Available on dot-v1"}
            </GlassBadge>
          </div>

          {repairPreview ? (
            <div className="space-y-2.5">
              <p className="text-xs text-[var(--ink-muted)]">
                <strong>Issue:</strong> {repairPreview.issue}
              </p>
              <p className="text-xs text-[var(--ink-muted)]">
                <strong>Repair:</strong> {repairPreview.resolution}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <div className="space-y-1">
                  <div className="text-[10px] font-semibold text-rose-400">
                    Attempt 0 (before repair)
                  </div>
                  <pre className="code-surface p-2 text-[10px] overflow-auto max-h-40">
                    {extractRepairWindow(repairPreview.attempt_0_code)}
                  </pre>
                </div>
                <div className="space-y-1">
                  <div className="text-[10px] font-semibold text-emerald-400">
                    Attempt 1 (after guard repair)
                  </div>
                  <pre className="code-surface p-2 text-[10px] overflow-auto max-h-40">
                    {extractRepairWindow(repairPreview.attempt_1_code)}
                  </pre>
                </div>
              </div>
              <div className="text-[11px] text-[var(--ink-soft)]">
                Static code diff preview — no Docker execution performed unless you trigger Optional
                Docker Verification below.
              </div>
            </div>
          ) : (
            <div className="glass-pane p-5 text-xs text-[var(--ink-muted)] space-y-2">
              <p>
                Select <strong>scores.py (numpy.dot · dot-v1)</strong> and click{" "}
                <strong>Generate Prototype</strong> to inspect how M3&apos;s bounded repair pass
                adds explicit length-mismatch guards matching Python&apos;s{" "}
                <code>ValueError</code>.
              </p>
              <div className="flex flex-wrap gap-1.5">
                {["generate", "build", "validate", "repair (bounded)", "export"].map((st) => (
                  <GlassBadge key={st} tone="blue">
                    {st}
                  </GlassBadge>
                ))}
              </div>
            </div>
          )}
        </GlassCard>
      </div>

      {/* Optional Docker Execution + Stored Runs & Export */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <GlassCard className="lg:col-span-5 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <GlassBadge tone="blue">Optional · Docker Sandbox</GlassBadge>
              <h3 className="font-bold text-sm mt-1">Container Parity &amp; Live SSE Trace</h3>
            </div>
            <GlassButton
              variant="secondary"
              onClick={onRunOptionalSandbox}
              disabled={!m3Online || !scope || sandboxRunning}
            >
              <Play size={14} />
              {sandboxRunning ? "Running..." : "Run Docker Suite"}
            </GlassButton>
          </div>
          <p className="text-xs text-[var(--ink-muted)]">
            Strictly optional — requires Docker Desktop and the 3 built sandbox worker images (
            <code>python</code>, <code>rust</code>, <code>go</code>). Zero-Docker prototype
            generation above always works independently.
          </p>
          {sandboxEvents.length > 0 ? (
            <div className="code-surface p-3 text-[11px] max-h-48 overflow-y-auto space-y-1">
              {sandboxEvents.map((e, idx) => (
                <div key={`${e.run_id}-${idx}`}>
                  <span className="opacity-60">[{e.target}]</span>{" "}
                  <strong>
                    {e.stage}:{e.status}
                  </strong>{" "}
                  #{e.attempt} — {e.message}
                </div>
              ))}
            </div>
          ) : (
            <div className="glass-pane p-4 text-[11px] text-[var(--ink-soft)]">
              No live SSE events yet. Start a container run (when Docker Desktop is up) to stream
              <code> mapping → build → repair → validation → benchmark → export</code> events here.
            </div>
          )}
        </GlassCard>

        <GlassCard className="lg:col-span-7 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <History size={16} className="text-[var(--accent-blue)]" />
              <h3 className="font-bold text-sm uppercase tracking-wider text-[var(--ink-soft)]">
                5. Stored Runs, Detail &amp; .zip Export
              </h3>
            </div>
            <GlassButton
              variant="secondary"
              onClick={loadRuns}
              disabled={!m3Online || loadingRuns}
              className="!py-1 !text-xs"
            >
              <RefreshCw size={12} className={loadingRuns ? "animate-spin" : ""} />
              Refresh
            </GlassButton>
          </div>

          {runs.length === 0 ? (
            <div className="glass-pane p-6 text-xs text-[var(--ink-muted)] text-center">
              No stored Docker runs in <code>migration_runs.db</code> yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
              <div className="md:col-span-5 space-y-1.5 max-h-60 overflow-y-auto pr-1">
                {runs.map((r) => (
                  <button
                    key={r.run_id}
                    type="button"
                    onClick={() => setSelectedRunId(r.run_id)}
                    className={`glass-capsule w-full text-left px-3 py-2 transition ${
                      selectedRunId === r.run_id
                        ? "!border-orange-400/70 ring-1 ring-orange-400/35"
                        : "hover:translate-x-0.5"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <code className="text-[11px] font-bold truncate">{r.run_id}</code>
                      <GlassBadge
                        tone={
                          r.status === "completed"
                            ? "pass"
                            : r.status === "failed"
                              ? "red"
                              : "orange"
                        }
                      >
                        {r.status}
                      </GlassBadge>
                    </div>
                    <div className="text-[10px] text-[var(--ink-soft)] mt-0.5 truncate">
                      {r.source} · {r.scope_id}
                    </div>
                  </button>
                ))}
              </div>

              <div className="md:col-span-7 glass-pane p-3.5 space-y-2.5 text-xs">
                {loadingDetail ? (
                  <div className="text-[var(--ink-soft)]">Loading run detail...</div>
                ) : selectedRunId && (runDetail || runResult) ? (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <code className="font-bold text-[11px]">{selectedRunId}</code>
                      <a
                        href={getRunExportUrl(selectedRunId)}
                        className="glass-badge glass-badge-orange cursor-pointer"
                        download={`${selectedRunId}.zip`}
                      >
                        <Download size={11} /> Export .zip
                      </a>
                    </div>
                    {runResult ? (
                      <div className="grid grid-cols-3 gap-1.5">
                        {runResult.results.map((tr) => (
                          <div key={tr.target} className="glass-card p-2 text-[11px]">
                            <div className="font-bold uppercase">{tr.target}</div>
                            <div>
                              {tr.passed}/{tr.total} pass
                            </div>
                            <div className="text-[10px] text-[var(--ink-soft)]">
                              build: {tr.build_ok ? "ok" : "fail"}
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : null}
                    {runDetail?.build_time_ms ? (
                      <div className="text-[11px] text-[var(--ink-muted)]">
                        <strong>build_time_ms:</strong>{" "}
                        {JSON.stringify(runDetail.build_time_ms)}
                      </div>
                    ) : null}
                    {runDetail?.repair_attempts ? (
                      <div className="text-[11px] text-[var(--ink-muted)]">
                        <strong>repair_attempts:</strong>{" "}
                        {JSON.stringify(runDetail.repair_attempts)}
                      </div>
                    ) : null}
                    {runDetail?.timing_scope ? (
                      <div className="text-[10px] text-[var(--ink-soft)]">
                        {runDetail.timing_scope}
                      </div>
                    ) : null}
                    {runDetail?.error ? (
                      <div className="text-[11px] text-rose-400">{runDetail.error}</div>
                    ) : null}
                  </>
                ) : (
                  <div className="text-[var(--ink-soft)]">
                    Select a run on the left to inspect stored metrics, repair attempts, and export
                    artifacts.
                  </div>
                )}
              </div>
            </div>
          )}
        </GlassCard>
      </div>
    </div>
  );
}
