import { useMemo } from "react";
import { ArrowRight, Code2, Folder, Layers, Sparkles } from "lucide-react";
import type { RepositoryAnalysis, TargetRecommendation } from "../types";
import {
  GlassBadge,
  GlassButton,
  GlassCard,
  GlassCommandBar,
  GlassSelectRow,
} from "../components/Glass";

const NON_CODE_LANGS = new Set(["Other", "Markdown", "JSON", "YAML", "TOML", "XML", "Solution"]);

function fitTone(fit: TargetRecommendation["fit"]): "pass" | "blue" | "orange" | "red" {
  if (fit === "best") return "pass";
  if (fit === "good") return "blue";
  if (fit === "moderate") return "orange";
  return "red";
}

export function ImportScopePage({
  repoInput,
  onRepoInputChange,
  onAnalyzeRepo,
  loadingRepo,
  analysis,
  selectedPaths,
  onTogglePath,
  onSetPaths,
  selectedSymbol,
  onSelectSymbol,
  targetRecs,
  selectedTarget,
  onSelectTarget,
  customTarget,
  onCustomTargetChange,
  verificationMode,
  verificationNote,
  onGenerateIntelligence,
  loadingIntel,
}: {
  repoInput: string;
  onRepoInputChange: (v: string) => void;
  onAnalyzeRepo: () => void;
  loadingRepo: boolean;
  analysis: RepositoryAnalysis | null;
  selectedPaths: string[];
  onTogglePath: (p: string) => void;
  onSetPaths: (paths: string[]) => void;
  selectedSymbol: string | null;
  onSelectSymbol: (s: string | null) => void;
  targetRecs: TargetRecommendation[];
  selectedTarget: string;
  onSelectTarget: (t: string) => void;
  customTarget: string;
  onCustomTargetChange: (t: string) => void;
  verificationMode: "sandbox_optional" | "intelligence_only";
  verificationNote: string;
  onGenerateIntelligence: () => void;
  loadingIntel: boolean;
}) {
  const folders = useMemo(() => {
    if (!analysis) return [];
    const counts = new Map<string, string[]>();
    for (const f of analysis.files) {
      if (NON_CODE_LANGS.has(f.language)) continue;
      const top = f.path.includes("/") ? f.path.split("/")[0] : "(root)";
      const arr = counts.get(top) ?? [];
      arr.push(f.path);
      counts.set(top, arr);
    }
    return [...counts.entries()];
  }, [analysis]);

  const allCodePaths = useMemo(
    () =>
      (analysis?.files ?? [])
        .filter((f) => !NON_CODE_LANGS.has(f.language))
        .map((f) => f.path),
    [analysis],
  );

  const singleFile =
    selectedPaths.length === 1
      ? analysis?.files.find((f) => f.path === selectedPaths[0])
      : undefined;

  const activeTarget = customTarget.trim() || selectedTarget;
  const activeRec = targetRecs.find((r) => r.id === selectedTarget && !customTarget.trim());

  return (
    <div className="space-y-6">
      {/* Hero */}
      <GlassCard className="p-6 sm:p-8">
        <div className="max-w-3xl mb-5">
          <div className="flex flex-wrap items-center gap-2 mb-3">
            <GlassBadge tone="orange">Step 1 · Multi-Language Repo Analyzer</GlassBadge>
            <GlassBadge tone="blue">Python · C# · C++ · Go · Rust · JS/TS · Java</GlassBadge>
          </div>
          <h1 className="text-2xl sm:text-4xl font-extrabold tracking-tight leading-tight">
            Intelligent migration{" "}
            <span
              className="bg-clip-text text-transparent"
              style={{
                backgroundImage: "linear-gradient(110deg, #e63946 0%, #ff6b2b 50%, #2563eb 100%)",
              }}
            >
              before you rewrite a line
            </span>
          </h1>
          <p className="text-sm sm:text-base text-[var(--ink-muted)] mt-2">
            Analyze any real repository, pick files/folders or the whole repo, choose a realistic
            same-family target (e.g. Flask → FastAPI, Go → Rust, C# WPF → Avalonia / C++), and get
            compatibility blockers, a phased roadmap, validation tests, and honest ROI.
          </p>
        </div>

        <GlassCommandBar
          value={repoInput}
          onChange={onRepoInputChange}
          onSubmit={onAnalyzeRepo}
          loading={loadingRepo}
          actionLabel="Analyze Repo"
          placeholder="Paste any GitHub URL or local repository path..."
          suggestions={[
            { label: "score_repo (Python)", value: "../3_migration_engine/fixtures/score_repo" },
            { label: "1_scroller-shot (C# WPF)", value: "https://github.com/SPSQZ/1_scroller-shot" },
            { label: "MigraForge repo", value: "https://github.com/SPSQZ/MigraForge" },
          ]}
        />
      </GlassCard>

      {analysis ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Left: Multi-file & Folder Picker */}
          <GlassCard className="lg:col-span-5 p-5 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="font-bold text-base">Select Files / Folder Scope</h2>
                <p
                  className="text-xs text-[var(--ink-soft)] truncate"
                  title={analysis.source}
                >
                  {analysis.primary_language || "Unknown"} ·{" "}
                  {analysis.role?.replace("_", " ")} · {analysis.total_files} files
                </p>
              </div>
              <GlassBadge tone="pass">{selectedPaths.length} selected</GlassBadge>
            </div>

            {/* Detected stack badges */}
            <div className="flex flex-wrap gap-1.5">
              {(analysis.frameworks ?? []).map((fw) => (
                <GlassBadge key={fw} tone="orange">
                  {fw}
                </GlassBadge>
              ))}
              {Object.entries(analysis.languages)
                .slice(0, 4)
                .map(([lang, count]) => (
                  <GlassBadge key={lang} tone="blue">
                    {lang}: {count}
                  </GlassBadge>
                ))}
              {(analysis.manifests ?? []).map((m) => (
                <GlassBadge key={m.path} tone="blue">
                  {m.kind}
                </GlassBadge>
              ))}
            </div>

            {/* Quick folder & bulk selection buttons */}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => onSetPaths(allCodePaths)}
                className="glass-badge glass-badge-pass cursor-pointer hover:brightness-105"
              >
                <Layers size={11} />
                All code ({allCodePaths.length})
              </button>
              {folders.map(([folder, fPaths]) => (
                <button
                  key={folder}
                  type="button"
                  onClick={() => onSetPaths(fPaths)}
                  className="glass-badge glass-badge-blue cursor-pointer hover:brightness-105"
                >
                  <Folder size={11} />
                  {folder} ({fPaths.length})
                </button>
              ))}
              <button
                type="button"
                onClick={() => onSetPaths([])}
                className="glass-badge glass-badge-red cursor-pointer hover:brightness-105"
              >
                Clear
              </button>
            </div>

            <div className="space-y-2 max-h-[410px] overflow-y-auto pr-1">
              {analysis.files.map((file) => {
                const isSel = selectedPaths.includes(file.path);
                const symCount = file.functions.length + file.classes.length;
                return (
                  <GlassSelectRow
                    key={file.path}
                    selected={isSel}
                    onClick={() => onTogglePath(file.path)}
                    title={file.path}
                    subtitle={`${file.language} · ${file.line_count} lines · ${symCount} sym`}
                    meta={
                      file.external_dependencies.length > 0 ? (
                        <GlassBadge tone="orange">
                          {file.external_dependencies.length} dep
                        </GlassBadge>
                      ) : file.platform_flags?.length ? (
                        <GlassBadge tone="red">{file.platform_flags[0]}</GlassBadge>
                      ) : null
                    }
                  />
                );
              })}
            </div>
          </GlassCard>

          {/* Right: Smart Same-Family Target Picker */}
          <GlassCard className="lg:col-span-7 p-5 space-y-5 flex flex-col justify-between">
            <div className="space-y-5">
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-bold text-base flex items-center gap-2">
                    <Sparkles size={17} className="text-[var(--accent-orange)]" />
                    Choose Target Language / Framework
                  </h2>
                  <GlassBadge tone={verificationMode === "sandbox_optional" ? "pass" : "blue"}>
                    {verificationMode === "sandbox_optional"
                      ? "Intel + Optional Sandbox (1–3 files)"
                      : "Full Intelligence Mode"}
                  </GlassBadge>
                </div>
                <p className="text-xs text-[var(--ink-soft)] mt-1">{verificationNote}</p>
              </div>

              {/* Optional symbol scope when exactly 1 file is selected */}
              {singleFile && singleFile.functions.length > 0 ? (
                <div className="space-y-2">
                  <div className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-soft)]">
                    Optional Function Focus · {singleFile.path}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => onSelectSymbol(null)}
                      className={`glass-badge cursor-pointer ${
                        selectedSymbol === null
                          ? "glass-badge-orange ring-1 ring-orange-400/50"
                          : "glass-badge-blue opacity-80"
                      }`}
                    >
                      Whole file
                    </button>
                    {singleFile.functions.slice(0, 8).map((fn) => (
                      <button
                        key={fn.name}
                        type="button"
                        onClick={() => onSelectSymbol(fn.name)}
                        className={`glass-badge cursor-pointer ${
                          selectedSymbol === fn.name
                            ? "glass-badge-orange ring-1 ring-orange-400/50"
                            : "glass-badge-blue opacity-80"
                        }`}
                      >
                        <Code2 size={11} />
                        {fn.name}({fn.args.join(", ")})
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}

              {/* Smart target recommendation cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {targetRecs.map((rec) => {
                  const active = !customTarget.trim() && selectedTarget === rec.id;
                  return (
                    <button
                      key={rec.id}
                      type="button"
                      onClick={() => {
                        onCustomTargetChange("");
                        onSelectTarget(rec.id);
                      }}
                      className={`glass-pane p-3.5 text-left transition-all ${
                        active
                          ? "!border-orange-400/80 ring-1 ring-orange-400/40"
                          : "hover:translate-y-[-1px]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span className="font-bold text-sm">{rec.label}</span>
                        <GlassBadge tone={fitTone(rec.fit)}>{rec.fit} fit</GlassBadge>
                      </div>
                      <div className="text-[11px] font-medium text-[var(--accent-blue)] mb-1">
                        {rec.category}
                      </div>
                      <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                        {rec.reason}
                      </p>
                      <div className="flex flex-wrap gap-1.5 mt-2 text-[10px] font-semibold text-[var(--ink-soft)]">
                        <span>Perf: {rec.perf_gain}</span>
                        <span>·</span>
                        <span>Effort: {rec.effort_hint}</span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Custom target input */}
              <div className="space-y-1.5">
                <label className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-soft)] block">
                  Or type any custom target (e.g. Swift, Zig, Elixir, Django)
                </label>
                <input
                  type="text"
                  value={customTarget}
                  onChange={(e) => onCustomTargetChange(e.target.value)}
                  placeholder="Optional custom target language or framework..."
                  className="glass-input w-full"
                />
              </div>

              {activeRec?.warnings.length ? (
                <div className="glass-pane p-3 border-amber-500/40 text-xs text-[var(--ink-muted)] space-y-1">
                  {activeRec.warnings.map((w) => (
                    <div key={w}>⚠ {w}</div>
                  ))}
                </div>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[var(--glass-edge-outer)]">
              <div className="text-xs text-[var(--ink-soft)]">
                Target: <strong className="text-[var(--ink)]">{activeTarget || "—"}</strong> ·{" "}
                Scope: <strong className="text-[var(--ink)]">{selectedPaths.length} file(s)</strong>
              </div>
              <GlassButton
                variant="primary"
                onClick={onGenerateIntelligence}
                disabled={loadingIntel || selectedPaths.length === 0 || !activeTarget}
              >
                {loadingIntel ? "Generating Plan..." : "Generate Migration Intelligence"}
                <ArrowRight size={16} />
              </GlassButton>
            </div>
          </GlassCard>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            {
              badge: "Multi-Language",
              tone: "blue" as const,
              title: "Real Repo Understanding",
              desc: "Reads manifests and source imports across Python, C#, C++, Go, Rust, JS/TS, and Java — detects frameworks and OS lock-in.",
            },
            {
              badge: "Same-Family Targets",
              tone: "orange" as const,
              title: "Compatibility & Blockers",
              desc: "Suggests realistic peers (Flask → FastAPI, WPF → Avalonia/C++/Rust, C++ → Rust) and honestly warns on poor fits.",
            },
            {
              badge: "Actionable Output",
              tone: "pass" as const,
              title: "Phased Plan & Validation Tests",
              desc: "Exports dependency-ordered MIGRATION_PLAN.md, tailored validation test files, and static ROI with Keep-Current option.",
            },
          ].map((c) => (
            <GlassCard key={c.title} className="p-5 space-y-2">
              <GlassBadge tone={c.tone}>{c.badge}</GlassBadge>
              <h3 className="font-bold text-base">{c.title}</h3>
              <p className="text-sm text-[var(--ink-muted)]">{c.desc}</p>
            </GlassCard>
          ))}
        </div>
      )}
    </div>
  );
}
