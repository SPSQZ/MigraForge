import { useState } from "react";
import { ArrowRight, Check, Code2, Copy, Download, Info, Map, Play, RotateCcw } from "lucide-react";
import type { IntelligenceReport, ProgressEvent, ScopeResponse } from "../types";
import type { PrototypeResult } from "../api/clients";
import { GlassBadge, GlassButton, GlassCard } from "../components/Glass";

export function MigrationPlanPage({
  intel,
  scope,
  m3Online,
  sandboxEvents,
  sandboxRunning,
  onRunOptionalSandbox,
  prototype,
  prototypeLoading,
  onGeneratePrototype,
  onOpenLab,
  onContinue,
}: {
  intel: IntelligenceReport | null;
  scope: ScopeResponse | null;
  m3Online: boolean;
  sandboxEvents: ProgressEvent[];
  sandboxRunning: boolean;
  onRunOptionalSandbox: () => void;
  prototype: PrototypeResult | null;
  prototypeLoading: boolean;
  onGeneratePrototype: () => void;
  onOpenLab: () => void;
  onContinue: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [activeFileIdx, setActiveFileIdx] = useState(0);
  const [copiedPatch, setCopiedPatch] = useState(false);

  if (!intel) {
    return (
      <GlassCard className="p-10 text-center space-y-3">
        <Map size={28} className="mx-auto text-[var(--accent-blue)]" />
        <h2 className="font-bold text-lg">No Migration Plan Generated Yet</h2>
        <p className="text-sm text-[var(--ink-muted)]">
          Pick your files and target in <strong>Analyze & Scope</strong> to build a phased roadmap.
        </p>
      </GlassCard>
    );
  }

  const copyMarkdown = () => {
    navigator.clipboard.writeText(intel.markdown_plan).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  const downloadMarkdown = () => {
    const blob = new Blob([intel.markdown_plan], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `MIGRATION_PLAN_${intel.target.replace(/[^A-Za-z0-9]+/g, "_")}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const copyPatch = () => {
    if (!prototype) return;
    navigator.clipboard.writeText(prototype.git_patch).catch(() => {});
    setCopiedPatch(true);
    window.setTimeout(() => setCopiedPatch(false), 1500);
  };

  const downloadPatch = () => {
    if (!prototype) return;
    const blob = new Blob([prototype.git_patch], { type: "text/x-diff" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${prototype.prototype_id}.patch`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const currentFile = prototype?.generated_files[activeFileIdx] ?? prototype?.generated_files[0];

  return (
    <div className="space-y-6">
      <GlassCard className="p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <GlassBadge tone="orange">Step 4 · Phased Migration Plan</GlassBadge>
            <GlassBadge tone="blue">
              {intel.roi_estimate.hours_min}–{intel.roi_estimate.hours_max} dev hrs (~
              {intel.roi_estimate.days_min}–{intel.roi_estimate.days_max} days)
            </GlassBadge>
          </div>
          <h2 className="text-2xl font-extrabold tracking-tight">
            {intel.source_language} → {intel.target} Roadmap
          </h2>
          <p className="text-xs text-[var(--ink-muted)]">
            Dependency-ordered phases: leaf/pure modules first, core logic next, high-coupling
            UI/API/OS boundaries last.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <GlassButton variant="secondary" onClick={copyMarkdown}>
            {copied ? <Check size={15} /> : <Copy size={15} />}
            {copied ? "Copied MD" : "Copy Markdown"}
          </GlassButton>
          <GlassButton variant="secondary" onClick={downloadMarkdown}>
            <Download size={15} />
            MIGRATION_PLAN.md
          </GlassButton>
          <GlassButton variant="primary" onClick={onContinue}>
            Tests & ROI
            <ArrowRight size={16} />
          </GlassButton>
        </div>
      </GlassCard>

      {/* Sequentially numbered phase cards */}
      <div className="space-y-4">
        {intel.phases.map((ph, idx) => (
          <GlassCard key={ph.phase} className="p-5 space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <GlassBadge tone="blue">Phase {idx + 1}</GlassBadge>
                  <GlassBadge
                    tone={ph.risk === "high" ? "red" : ph.risk === "medium" ? "orange" : "pass"}
                  >
                    {ph.risk} risk
                  </GlassBadge>
                  <span className="text-xs font-semibold text-[var(--ink-soft)]">
                    {ph.hours_min}–{ph.hours_max} hrs est.
                  </span>
                </div>
                <h3 className="text-lg font-extrabold mt-1.5">{ph.title}</h3>
              </div>
            </div>

            <p className="text-sm text-[var(--ink-muted)]">{ph.rationale}</p>

            {ph.files.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {ph.files.map((f) => (
                  <GlassBadge key={f} tone="orange">
                    {f}
                  </GlassBadge>
                ))}
              </div>
            ) : null}

            <ul className="space-y-1.5 text-sm text-[var(--ink)] list-disc list-inside">
              {ph.tasks.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>

            <div className="glass-pane px-3.5 py-2 text-xs text-[var(--ink-muted)] flex items-center gap-2">
              <RotateCcw size={13} className="text-[var(--accent-blue)] shrink-0" />
              <span>
                <strong>Rollback:</strong> {ph.rollback}
              </span>
            </div>
          </GlassCard>
        ))}
      </div>

      {/* Prototype & Optional Docker Verification (1–3 pure Python files -> Rust/Go) */}
      {intel.verification_mode === "sandbox_optional" ? (
        <GlassCard className="p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <GlassBadge tone="pass">Optional · 1–3 File Prototype &amp; Sandbox</GlassBadge>
                <GlassBadge tone={m3Online ? "pass" : "orange"}>
                  {m3Online ? "Engine online" : "Engine offline"}
                </GlassBadge>
              </div>
              <p className="text-xs text-[var(--ink-muted)] mt-1">
                Generate starter <strong>{intel.target}</strong> code, interop bridge, and a{" "}
                <code>changes.patch</code> <strong>without Docker</strong> — or optionally run
                container verification if Docker Desktop is ready.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <GlassButton
                variant="primary"
                onClick={onGeneratePrototype}
                disabled={!m3Online || !scope || prototypeLoading}
              >
                <Code2 size={14} />
                {prototypeLoading ? "Generating..." : "Generate Code & Patch"}
              </GlassButton>
              <GlassButton
                variant="secondary"
                onClick={onRunOptionalSandbox}
                disabled={!m3Online || !scope || sandboxRunning}
              >
                <Play size={14} />
                {sandboxRunning ? "Running Docker..." : "Verify Slice in Docker"}
              </GlassButton>
            </div>
          </div>

          {prototype ? (
            <div className="space-y-3 pt-2 border-t border-[var(--glass-edge-outer)]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <GlassBadge tone="blue">
                    {prototype.mode} · {prototype.interop_strategy} interop
                  </GlassBadge>
                  {prototype.generated_files.map((f, i) => (
                    <button
                      key={f.path}
                      type="button"
                      onClick={() => setActiveFileIdx(i)}
                      className={`glass-badge cursor-pointer ${
                        i === activeFileIdx ? "glass-badge-orange" : "glass-badge-blue opacity-75"
                      }`}
                    >
                      {f.path}
                    </button>
                  ))}
                </div>
                <div className="flex gap-2">
                  <GlassButton variant="secondary" onClick={copyPatch} className="!py-1 !text-xs">
                    {copiedPatch ? <Check size={12} /> : <Copy size={12} />}
                    {copiedPatch ? "Copied" : "Copy Patch"}
                  </GlassButton>
                  <GlassButton variant="secondary" onClick={downloadPatch} className="!py-1 !text-xs">
                    <Download size={12} />
                    changes.patch
                  </GlassButton>
                </div>
              </div>

              {currentFile ? (
                <pre className="code-surface p-3.5 text-xs overflow-auto max-h-72">
                  {currentFile.content}
                </pre>
              ) : null}

              {prototype.warnings.length > 0 ? (
                <div className="text-xs text-[var(--ink-soft)]">
                  {prototype.warnings.join(" · ")}
                </div>
              ) : null}
            </div>
          ) : null}

          {sandboxEvents.length > 0 ? (
            <div className="code-surface p-3 text-xs max-h-40 overflow-y-auto space-y-1">
              {sandboxEvents.map((e, idx) => (
                <div key={`${e.run_id}-${idx}`}>
                  <span className="opacity-60">[{e.target}]</span> {e.stage}:{e.status} —{" "}
                  {e.message}
                </div>
              ))}
            </div>
          ) : null}
        </GlassCard>
      ) : (
        <GlassCard className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Info size={16} className="text-[var(--accent-blue)] shrink-0" />
            <p className="text-xs text-[var(--ink-muted)]">
              <strong>Intelligence-only mode:</strong> {intel.verification_note} You can still test
              code generation, interop bridges, repair previews, and <code>.zip</code> exports on
              the built-in Python fixtures in <strong>Lab &amp; Export</strong>.
            </p>
          </div>
          <GlassButton variant="secondary" onClick={onOpenLab} className="shrink-0 !py-1.5 !text-xs">
            Open Lab &amp; Export
            <ArrowRight size={14} />
          </GlassButton>
        </GlassCard>
      )}
    </div>
  );
}
