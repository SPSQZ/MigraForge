import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Award, Check, CheckSquare, Copy, Download, ShieldCheck } from "lucide-react";
import type { IntelligenceReport, PriorityPreset, ThemeMode } from "../types";
import type { CostInput } from "../api/clients";
import {
  GlassBadge,
  GlassButton,
  GlassCard,
  GlassTabs,
  GlassToggle,
} from "../components/Glass";

const PRESETS: Array<{ id: PriorityPreset; label: string }> = [
  { id: "balanced", label: "Balanced" },
  { id: "performance_first", label: "Performance First" },
  { id: "low_risk", label: "Low Risk" },
  { id: "cost_saving", label: "Cost Saving" },
];

export function TestsRoiPage({
  intel,
  preset,
  onPresetChange,
  includeCosts,
  onIncludeCostsChange,
  costForm,
  onCostFormChange,
  onRecalculate,
  loading,
  theme,
}: {
  intel: IntelligenceReport | null;
  preset: PriorityPreset;
  onPresetChange: (p: PriorityPreset) => void;
  includeCosts: boolean;
  onIncludeCostsChange: (v: boolean) => void;
  costForm: CostInput;
  onCostFormChange: (next: CostInput) => void;
  onRecalculate: () => void;
  loading: boolean;
  theme: ThemeMode;
}) {
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const [copiedTest, setCopiedTest] = useState(false);

  if (!intel) {
    return (
      <GlassCard className="p-10 text-center space-y-3">
        <CheckSquare size={28} className="mx-auto text-[var(--accent-orange)]" />
        <h2 className="font-bold text-lg">No Validation Suite or ROI Loaded Yet</h2>
        <p className="text-sm text-[var(--ink-muted)]">
          Generate a Migration Intelligence report in <strong>Analyze & Scope</strong> first.
        </p>
      </GlassCard>
    );
  }

  const roi = intel.roi_estimate;
  const toggleCheck = (id: string) =>
    setCheckedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const copyTest = () => {
    navigator.clipboard.writeText(intel.starter_test_file.content).catch(() => {});
    setCopiedTest(true);
    window.setTimeout(() => setCopiedTest(false), 1500);
  };

  const downloadTest = () => {
    const blob = new Blob([intel.starter_test_file.content], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = intel.starter_test_file.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const downloadJson = () => {
    const blob = new Blob([JSON.stringify(intel, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `migraforge-intelligence-${intel.target.replace(/[^A-Za-z0-9]+/g, "_")}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const chartData = [
    {
      name: `Keep ${intel.source_language}`,
      score: roi.keep_current_score,
      color: "#2563eb",
    },
    {
      name: `Migrate → ${intel.target}`,
      score: roi.target_roi_score,
      color: roi.recommend_keep_current ? "#ef4444" : "#ff6b2b",
    },
  ];

  const categoryData = Object.entries(roi.category_scores).map(([k, v]) => ({
    name: k.replace("_", " "),
    score: v,
  }));

  const axisColor = theme === "dark" ? "#a6b2c7" : "#516076";
  const gridColor = theme === "dark" ? "rgba(255,255,255,0.1)" : "rgba(15,23,42,0.08)";

  return (
    <div className="space-y-6">
      {/* Recommendation Hero */}
      <GlassCard className="p-6 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-2 max-w-3xl">
            <div className="flex flex-wrap items-center gap-2">
              <GlassBadge tone={roi.recommend_keep_current ? "blue" : "pass"}>
                {roi.recommend_keep_current ? <ShieldCheck size={12} /> : <Award size={12} />}
                {roi.recommend_keep_current ? "Keep Current Stack Recommended" : "Migration Viable"}
              </GlassBadge>
              <GlassBadge tone="orange">Static Intelligence Estimate</GlassBadge>
              {roi.llm_enhanced ? <GlassBadge tone="pass">AI-Enhanced Summary</GlassBadge> : null}
            </div>
            <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
              {roi.headline}
            </h2>
            <p className="text-sm text-[var(--ink-muted)]">{roi.explanation}</p>
            <div className="flex flex-wrap gap-2 pt-1 text-xs">
              <GlassBadge tone="blue">
                Perf gain: {roi.directional_impact.performance}
              </GlassBadge>
              <GlassBadge tone="blue">
                Maintainability: {roi.directional_impact.maintainability}
              </GlassBadge>
              <GlassBadge tone="blue">
                Portability: {roi.directional_impact.portability}
              </GlassBadge>
              <GlassBadge tone="orange">
                Est. {roi.hours_min}–{roi.hours_max} hrs ({roi.days_min}–{roi.days_max} days)
              </GlassBadge>
            </div>
          </div>

          <div className="flex flex-col items-start lg:items-end gap-2.5 shrink-0">
            <div className="glass-pane px-4 py-3 text-right">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-soft)]">
                Financial Payback
              </div>
              <div className="text-xl font-extrabold tabular-nums">
                {roi.estimated_payback_months != null
                  ? `${roi.estimated_payback_months} mo`
                  : "Unknown"}
              </div>
              {roi.estimated_migration_cost_usd != null ? (
                <div className="text-[11px] text-[var(--ink-soft)]">
                  Est. cost: ${roi.estimated_migration_cost_usd.toLocaleString()}
                </div>
              ) : null}
            </div>
            <GlassButton variant="secondary" onClick={downloadJson}>
              <Download size={14} />
              Export Full JSON
            </GlassButton>
          </div>
        </div>

        <p className="text-[11px] text-[var(--ink-soft)]">{roi.disclaimer}</p>
      </GlassCard>

      {/* Priority & Cost Controls */}
      <GlassCard className="p-5 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-soft)]">
              Decision Priority
            </div>
            <GlassTabs
              tabs={PRESETS}
              active={preset}
              onChange={onPresetChange}
              layoutId="intel-preset-tab"
            />
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <GlassToggle
              checked={includeCosts}
              onChange={onIncludeCostsChange}
              label="Cost Assumptions"
            />
            <GlassButton variant="primary" onClick={onRecalculate} disabled={loading}>
              {loading ? "Updating..." : "Recalculate"}
            </GlassButton>
          </div>
        </div>

        {includeCosts ? (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
            <label className="text-xs font-medium text-[var(--ink-muted)] space-y-1 block">
              Monthly Infra Cost ($)
              <input
                type="number"
                className="glass-input w-full"
                value={costForm.monthly_infra_cost_usd ?? ""}
                onChange={(e) =>
                  onCostFormChange({
                    ...costForm,
                    monthly_infra_cost_usd: e.target.value ? Number(e.target.value) : null,
                  })
                }
              />
            </label>
            <label className="text-xs font-medium text-[var(--ink-muted)] space-y-1 block">
              Affected Infra Share (0–1)
              <input
                type="number"
                step="0.1"
                min={0}
                max={1}
                className="glass-input w-full"
                value={costForm.migrated_component_infra_share ?? 0.5}
                onChange={(e) =>
                  onCostFormChange({
                    ...costForm,
                    migrated_component_infra_share: Number(e.target.value),
                  })
                }
              />
            </label>
            <label className="text-xs font-medium text-[var(--ink-muted)] space-y-1 block">
              Engineering Hourly Rate ($)
              <input
                type="number"
                className="glass-input w-full"
                value={costForm.engineering_hourly_rate_usd ?? 60}
                onChange={(e) =>
                  onCostFormChange({
                    ...costForm,
                    engineering_hourly_rate_usd: Number(e.target.value),
                  })
                }
              />
            </label>
          </div>
        ) : null}
      </GlassCard>

      {/* ROI Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <GlassCard className="p-5 space-y-3">
          <h3 className="font-bold text-sm">Keep Current vs Migrate (Weighted 0–100)</h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis dataKey="name" stroke={axisColor} fontSize={12} />
                <YAxis domain={[0, 100]} stroke={axisColor} fontSize={12} />
                <Tooltip
                  contentStyle={{
                    borderRadius: 14,
                    border: "1px solid rgba(148,163,184,0.3)",
                    background: theme === "dark" ? "#0f172a" : "#ffffff",
                  }}
                />
                <Bar dataKey="score" radius={[12, 12, 0, 0]}>
                  {chartData.map((d) => (
                    <Cell key={d.name} fill={d.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassCard>

        <GlassCard className="p-5 space-y-3">
          <h3 className="font-bold text-sm">Category Scores ({intel.target})</h3>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={categoryData}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
                <XAxis dataKey="name" stroke={axisColor} fontSize={10} />
                <YAxis domain={[0, 100]} stroke={axisColor} fontSize={12} />
                <Tooltip
                  contentStyle={{
                    borderRadius: 14,
                    border: "1px solid rgba(148,163,184,0.3)",
                    background: theme === "dark" ? "#0f172a" : "#ffffff",
                  }}
                />
                <Bar dataKey="score" fill="#ff6b2b" radius={[10, 10, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassCard>
      </div>

      {/* Validation Checklist + Starter Test File */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <GlassCard className="lg:col-span-6 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-base">Validation Test Checklist</h3>
            <GlassBadge tone="blue">
              {checkedIds.length} / {intel.validation_cases.length} done
            </GlassBadge>
          </div>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {intel.validation_cases.map((vc) => {
              const done = checkedIds.includes(vc.id);
              return (
                <button
                  key={vc.id}
                  type="button"
                  onClick={() => toggleCheck(vc.id)}
                  className="glass-pane w-full p-3 text-left flex items-start gap-3 hover:border-blue-400/50 transition"
                >
                  <span
                    className={`mt-0.5 w-5 h-5 rounded-md shrink-0 flex items-center justify-center border ${
                      done
                        ? "bg-emerald-500 border-emerald-400 text-white"
                        : "border-[var(--glass-edge-outer)]"
                    }`}
                  >
                    {done ? <Check size={12} strokeWidth={3} /> : null}
                  </span>
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-xs font-bold font-mono">{vc.id}</span>
                      <GlassBadge tone={vc.priority === "must" ? "red" : "blue"}>
                        {vc.category}
                      </GlassBadge>
                    </div>
                    <p className="text-xs text-[var(--ink)]">{vc.description}</p>
                    <p className="text-[11px] text-[var(--ink-soft)]">
                      Expected: {vc.expected}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </GlassCard>

        <GlassCard className="lg:col-span-6 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-bold text-base">Generated Starter Test File</h3>
              <p className="text-xs text-[var(--ink-soft)] font-mono">
                {intel.starter_test_file.filename}
              </p>
            </div>
            <div className="flex gap-2">
              <GlassButton variant="secondary" onClick={copyTest} className="!py-1.5 !text-xs">
                {copiedTest ? <Check size={13} /> : <Copy size={13} />}
                {copiedTest ? "Copied" : "Copy"}
              </GlassButton>
              <GlassButton variant="secondary" onClick={downloadTest} className="!py-1.5 !text-xs">
                <Download size={13} />
                Download
              </GlassButton>
            </div>
          </div>
          <pre className="code-surface p-3.5 text-xs overflow-auto max-h-80">
            {intel.starter_test_file.content}
          </pre>
        </GlassCard>
      </div>
    </div>
  );
}
