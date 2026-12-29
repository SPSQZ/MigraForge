import { AlertTriangle, ArrowRight, CheckCircle2, Layers, ShieldAlert } from "lucide-react";
import type { IntelligenceReport } from "../types";
import { GlassBadge, GlassButton, GlassCard } from "../components/Glass";

export function CompatibilityPage({
  intel,
  onContinue,
}: {
  intel: IntelligenceReport | null;
  onContinue: () => void;
}) {
  if (!intel) {
    return (
      <GlassCard className="p-10 text-center space-y-3">
        <ShieldAlert size={28} className="mx-auto text-[var(--accent-orange)]" />
        <h2 className="font-bold text-lg">No Compatibility Report Yet</h2>
        <p className="text-sm text-[var(--ink-muted)]">
          Analyze a repository and click <strong>Generate Migration Intelligence</strong> first.
        </p>
      </GlassCard>
    );
  }

  const scoreTone =
    intel.compatibility_rating === "high"
      ? "pass"
      : intel.compatibility_rating === "medium"
        ? "orange"
        : "red";

  return (
    <div className="space-y-6">
      {/* Header summary */}
      <GlassCard className="p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-5">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <GlassBadge tone="orange">Step 3 · Compatibility & Blockers</GlassBadge>
            <GlassBadge tone="blue">
              {intel.source_language} → {intel.target}
            </GlassBadge>
            <GlassBadge tone={intel.target_fit === "poor" ? "red" : "pass"}>
              Target fit: {intel.target_fit}
            </GlassBadge>
          </div>
          <h2 className="text-2xl font-extrabold tracking-tight">
            Compatibility Score: {intel.compatibility_score.toFixed(0)} / 100
          </h2>
          <p className="text-xs text-[var(--ink-muted)]">
            {intel.selected_paths.length} file(s) · {intel.total_loc} lines of code ·{" "}
            {intel.blockers.length} blocker(s)/risk(s) detected ·{" "}
            <em>Estimated from static analysis signals</em>
          </p>
        </div>

        <div className="flex items-center gap-3">
          <GlassBadge tone={scoreTone} className="!text-sm !px-4 !py-2">
            {intel.compatibility_rating.toUpperCase()} COMPATIBILITY
          </GlassBadge>
          <GlassButton variant="primary" onClick={onContinue}>
            Open Phased Plan
            <ArrowRight size={16} />
          </GlassButton>
        </div>
      </GlassCard>

      {/* Blockers & Platform Issues */}
      <GlassCard className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-base flex items-center gap-2">
            <AlertTriangle size={18} className="text-[var(--accent-red)]" />
            Platform & Compatibility Issues ({intel.blockers.length})
          </h3>
        </div>

        {intel.blockers.length === 0 ? (
          <div className="glass-pane p-4 flex items-center gap-2 text-sm text-[var(--ink-muted)]">
            <CheckCircle2 size={18} className="text-emerald-500 shrink-0" />
            No major OS lock-in, FFI, or target-mismatch blockers detected statically.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {intel.blockers.map((b) => (
              <div key={b.id} className="glass-pane p-4 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <h4 className="font-bold text-sm">{b.title}</h4>
                  <GlassBadge
                    tone={b.severity === "high" ? "red" : b.severity === "medium" ? "orange" : "blue"}
                  >
                    {b.severity}
                  </GlassBadge>
                </div>
                <p className="text-xs text-[var(--ink-muted)]">{b.detail}</p>
                <div className="text-xs bg-blue-500/10 rounded-xl px-3 py-2 text-[var(--ink)]">
                  <strong>Mitigation:</strong> {b.mitigation}
                </div>
                {b.files.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {b.files.slice(0, 6).map((f) => (
                      <GlassBadge key={f} tone="blue">
                        {f.split("/").slice(-1)[0]}
                      </GlassBadge>
                    ))}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </GlassCard>

      {/* Dependency / Framework Mapping Table */}
      <GlassCard className="p-5 space-y-3 overflow-x-auto">
        <h3 className="font-bold text-base flex items-center gap-2">
          <Layers size={18} className="text-[var(--accent-blue)]" />
          Dependency & Framework Replacements ({intel.dependency_mappings.length})
        </h3>
        {intel.dependency_mappings.length === 0 ? (
          <div className="glass-pane p-4 text-sm text-[var(--ink-muted)]">
            No third-party dependencies or framework APIs detected in the selected scope.
          </div>
        ) : (
          <table className="w-full text-sm text-left min-w-[680px]">
            <thead>
              <tr className="text-xs uppercase tracking-wider text-[var(--ink-soft)] border-b border-[var(--glass-edge-outer)]">
                <th className="py-2.5 pr-3">Source</th>
                <th className="py-2.5 px-3">Suggested Target</th>
                <th className="py-2.5 px-3">Status</th>
                <th className="py-2.5 px-3">Effort</th>
                <th className="py-2.5 pl-3">Notes / Breaking Changes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--glass-edge-outer)]">
              {intel.dependency_mappings.map((m) => (
                <tr key={m.source_dependency}>
                  <td className="py-3 pr-3 font-mono text-xs font-semibold">
                    {m.source_dependency}
                  </td>
                  <td className="py-3 px-3 text-xs font-semibold">{m.replacement}</td>
                  <td className="py-3 px-3">
                    <GlassBadge
                      tone={
                        m.status === "compatible" || m.status === "mapped"
                          ? "pass"
                          : m.status === "gap"
                            ? "red"
                            : "orange"
                      }
                    >
                      {m.status}
                    </GlassBadge>
                  </td>
                  <td className="py-3 px-3 text-xs capitalize">{m.effort}</td>
                  <td className="py-3 pl-3 text-xs text-[var(--ink-muted)]">{m.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </GlassCard>
    </div>
  );
}
