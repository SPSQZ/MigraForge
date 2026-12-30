import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import {
  analyzeRepository,
  ApiError,
  checkAllServices,
  createScope,
  fetchSmartTargets,
  generatePrototype,
  runIntelligenceAnalysis,
  startOptionalSandbox,
  subscribeExperimentEvents,
  type CostInput,
  type PrototypeResult,
} from "./api/clients";
import { Header } from "./components/Header";
import { GlassBadge } from "./components/Glass";
import { BlastRadiusPage } from "./pages/BlastRadiusPage";
import { CompatibilityPage } from "./pages/CompatibilityPage";
import { ImportScopePage } from "./pages/ImportScopePage";
import { LabPage } from "./pages/LabPage";
import { MigrationPlanPage } from "./pages/MigrationPlanPage";
import { TestsRoiPage } from "./pages/TestsRoiPage";
import type {
  BlastRadiusReport,
  IntelligenceReport,
  PriorityPreset,
  ProgressEvent,
  ProvenanceMode,
  RepositoryAnalysis,
  ScopeResponse,
  ServiceStatus,
  TabId,
  TargetRecommendation,
  ThemeMode,
} from "./types";

interface ToastItem {
  id: number;
  tone: "orange" | "red" | "blue" | "pass";
  text: string;
}

const NON_CODE_LANGS = new Set(["Other", "Markdown", "JSON", "YAML", "TOML", "XML", "Solution"]);

class TabErrorBoundary extends Component<
  { resetKey: string; children: ReactNode },
  { hasError: boolean; message: string }
> {
  state = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error?.message || "Unexpected render error" };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.hasError) {
      this.setState({ hasError: false, message: "" });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="glass-card p-8 text-center space-y-3">
          <h2 className="font-bold text-lg">This tab hit an unexpected error</h2>
          <p className="text-xs text-[var(--ink-muted)]">{this.state.message}</p>
          <button
            type="button"
            className="glass-btn glass-btn-secondary"
            onClick={() => this.setState({ hasError: false, message: "" })}
          >
            <span className="relative z-10">Retry Tab</span>
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = localStorage.getItem("migraforge-theme");
    if (saved === "light" || saved === "dark") return saved;
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const [rippleKey, setRippleKey] = useState(0);
  const [activeTab, setActiveTab] = useState<TabId>("import");
  const [services, setServices] = useState<ServiceStatus>({ m1: false, m2: false, m3: false });
  const [provenance, setProvenance] = useState<ProvenanceMode>("offline");
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const [repoInput, setRepoInput] = useState("https://github.com/SPSQZ/1_scroller-shot");
  const [analysis, setAnalysis] = useState<RepositoryAnalysis | null>(null);
  const [selectedPaths, setSelectedPaths] = useState<string[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);

  const [targetRecs, setTargetRecs] = useState<TargetRecommendation[]>([]);
  const [selectedTarget, setSelectedTarget] = useState("");
  const [customTarget, setCustomTarget] = useState("");
  const [verificationMode, setVerificationMode] = useState<"sandbox_optional" | "intelligence_only">(
    "intelligence_only",
  );
  const [verificationNote, setVerificationNote] = useState(
    "Select files to see recommended targets and verification mode.",
  );

  const [scope, setScope] = useState<ScopeResponse | null>(null);
  const [blast, setBlast] = useState<BlastRadiusReport | null>(null);
  const [intel, setIntel] = useState<IntelligenceReport | null>(null);

  const [preset, setPreset] = useState<PriorityPreset>("balanced");
  const [includeCosts, setIncludeCosts] = useState(false);
  const [costForm, setCostForm] = useState<CostInput>({
    monthly_infra_cost_usd: 1200,
    migrated_component_infra_share: 0.5,
    engineering_hourly_rate_usd: 60,
  });

  const [sandboxEvents, setSandboxEvents] = useState<ProgressEvent[]>([]);
  const [sandboxRunning, setSandboxRunning] = useState(false);
  const [prototype, setPrototype] = useState<PrototypeResult | null>(null);
  const [prototypeLoading, setPrototypeLoading] = useState(false);

  const [loadingRepo, setLoadingRepo] = useState(false);
  const [loadingIntel, setLoadingIntel] = useState(false);
  const sseRef = useRef<(() => void) | null>(null);

  const pushToast = useCallback((tone: ToastItem["tone"], text: string) => {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => {
      if (prev.some((t) => t.text === text)) return prev;
      return [...prev.slice(-3), { id, tone, text }];
    });
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5000);
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("migraforge-theme", theme);
  }, [theme]);

  const toggleTheme = () => {
    setRippleKey((k) => k + 1);
    setTheme((prev) => (prev === "light" ? "dark" : "light"));
  };

  const refreshServices = useCallback(async () => {
    const status = await checkAllServices();
    setServices(status);
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [activeTab]);

  useEffect(() => {
    refreshServices();
    const interval = window.setInterval(refreshServices, 15000);
    return () => {
      window.clearInterval(interval);
      sseRef.current?.();
    };
  }, [refreshServices]);

  const formatError = (err: unknown) => {
    if (err instanceof ApiError) return `HTTP ${err.status}: ${err.message}`;
    if (err instanceof Error) return err.message;
    return String(err);
  };

  // Refresh smart target options whenever repo analysis or selectedPaths change.
  const refreshTargets = useCallback(
    async (repoAnalysis: RepositoryAnalysis, paths: string[], keepSelection = false) => {
      try {
        const flags = Array.from(
          new Set(
            repoAnalysis.files
              .filter((f) => paths.includes(f.path))
              .flatMap((f) => f.platform_flags ?? []),
          ),
        );
        const res = await fetchSmartTargets({
          primary_language: repoAnalysis.primary_language || "Unknown",
          frameworks: repoAnalysis.frameworks || [],
          role: repoAnalysis.role || "library_or_cli",
          platform_flags: flags.length > 0 ? flags : repoAnalysis.platform_flags || [],
          selected_paths: paths,
        });
        setTargetRecs(res.recommendations);
        setVerificationMode(res.verification_mode);
        setVerificationNote(res.verification_note);
        if (!keepSelection && res.recommendations.length > 0) {
          setSelectedTarget(res.recommendations[0].id);
        }
      } catch {
        // Ignore if M2 temporarily offline.
      }
    },
    [],
  );

  const handleAnalyzeRepo = async () => {
    if (!repoInput.trim()) return;
    setLoadingRepo(true);
    try {
      const res = await analyzeRepository(repoInput.trim());
      const repo = res.analysis;
      setAnalysis(repo);
      const codePaths = repo.files
        .filter((f) => !NON_CODE_LANGS.has(f.language))
        .map((f) => f.path);
      // Default to all code files for multi-file repos up to 25 files, else top interesting file.
      const initialPaths =
        codePaths.length > 0 && codePaths.length <= 25
          ? codePaths
          : codePaths.slice(0, 12).length > 0
            ? codePaths.slice(0, 12)
            : repo.files[0]
              ? [repo.files[0].path]
              : [];
      setSelectedPaths(initialPaths);
      setSelectedSymbol(null);
      setCustomTarget("");
      setScope(null);
      setBlast(null);
      setIntel(null);
      setSandboxEvents([]);
      setProvenance("live");
      await refreshTargets(repo, initialPaths, false);
      const fwText = repo.frameworks?.length ? ` · ${repo.frameworks.join(", ")}` : "";
      pushToast(
        "pass",
        `Analyzed ${repo.total_files} files (${repo.primary_language || "Unknown"}${fwText}).`,
      );
    } catch (err) {
      pushToast("red", `Analysis failed: ${formatError(err)}`);
    } finally {
      setLoadingRepo(false);
    }
  };

  const handleTogglePath = (path: string) => {
    setSelectedPaths((prev) => {
      const next = prev.includes(path) ? prev.filter((p) => p !== path) : [...prev, path];
      if (analysis) refreshTargets(analysis, next, true);
      if (next.length !== 1) setSelectedSymbol(null);
      return next;
    });
  };

  const handleSetPaths = (paths: string[]) => {
    setSelectedPaths(paths);
    if (paths.length !== 1) setSelectedSymbol(null);
    if (analysis) refreshTargets(analysis, paths, true);
  };

  const handleGenerateIntelligence = async (overridePreset?: PriorityPreset) => {
    if (!analysis || selectedPaths.length === 0) return;
    const chosenTarget = customTarget.trim() || selectedTarget;
    if (!chosenTarget) {
      pushToast("orange", "Pick a target language/framework first.");
      return;
    }
    const chosenPreset = overridePreset ?? preset;
    setLoadingIntel(true);
    try {
      const sc = await createScope({
        repo_id: analysis.repo_id,
        paths: selectedPaths,
        symbol: selectedPaths.length === 1 ? selectedSymbol : null,
        target_languages: [chosenTarget],
      });
      setScope(sc);
      setBlast(sc.blast_radius ?? null);

      const report = await runIntelligenceAnalysis({
        analysis,
        selected_paths: selectedPaths,
        target: chosenTarget,
        priority_preset: chosenPreset,
        cost_assumptions: includeCosts ? costForm : null,
      });
      setIntel(report);
      setVerificationMode(report.verification_mode);
      setVerificationNote(report.verification_note);
      setProvenance("estimated");
      if (!overridePreset) {
        pushToast(
          "pass",
          `Migration plan ready: ${report.source_language} → ${report.target} (${report.compatibility_score.toFixed(0)}/100 compat).`,
        );
        setActiveTab("blast");
      } else {
        pushToast("pass", `ROI recalculated for "${chosenPreset}".`);
      }
    } catch (err) {
      pushToast("red", `Intelligence failed: ${formatError(err)}`);
    } finally {
      setLoadingIntel(false);
    }
  };

  const handlePresetChange = (next: PriorityPreset) => {
    setPreset(next);
    if (intel) handleGenerateIntelligence(next);
  };

  const handleRunOptionalSandbox = async () => {
    if (!scope || !services.m3) return;
    setSandboxRunning(true);
    setSandboxEvents([]);
    sseRef.current?.();
    try {
      const accepted = await startOptionalSandbox({
        scope_id: scope.scope_id,
        mapping_ids: [],
        repair_budget: 1,
        timeout_s: 30,
      });
      pushToast("blue", `Optional sandbox started (${accepted.run_id}).`);
      sseRef.current = subscribeExperimentEvents(
        accepted.run_id,
        (ev) => setSandboxEvents((prev) => [...prev, ev]),
        () => setSandboxRunning(false),
      );
    } catch (err) {
      setSandboxRunning(false);
      pushToast("orange", `Optional sandbox skipped: ${formatError(err)}`);
    }
  };

  const handleGenerateCustomPrototype = async (payload: {
    target: "rust" | "go";
    files: Array<{ path: string; content: string }>;
    dependency_mapping?: Record<string, string>;
    sample_id?: string | null;
    guard_lengths?: boolean;
  }) => {
    setPrototypeLoading(true);
    try {
      const res = await generatePrototype({
        ...payload,
        deterministic: true,
      });
      setPrototype(res);
      pushToast(
        "pass",
        `Generated ${res.generated_files.length} prototype file(s) & patch (${res.mode}).`,
      );
    } catch (err) {
      pushToast("red", `Prototype failed: ${formatError(err)}`);
    } finally {
      setPrototypeLoading(false);
    }
  };

  const handleGeneratePrototype = async () => {
    if (!scope || !intel) return;
    const tgt = intel.target.toLowerCase().includes("rust") ? "rust" : "go";
    const depMap: Record<string, string> = {};
    for (const m of intel.dependency_mappings) {
      if (m.status === "mapped") depMap[m.source_dependency] = m.replacement.split(" ")[0];
    }
    await handleGenerateCustomPrototype({
      target: tgt,
      files: scope.files.slice(0, 3),
      dependency_mapping: depMap,
    });
  };

  const handleReset = () => {
    sseRef.current?.();
    setAnalysis(null);
    setSelectedPaths([]);
    setSelectedSymbol(null);
    setTargetRecs([]);
    setSelectedTarget("");
    setCustomTarget("");
    setScope(null);
    setBlast(null);
    setIntel(null);
    setSandboxEvents([]);
    setPrototype(null);
    setProvenance("offline");
    setActiveTab("import");
  };

  return (
    <div className="relative min-h-screen flex flex-col">
      <div className="ambient-stage" aria-hidden="true">
        <div className="ambient-orb orb-orange" />
        <div className="ambient-orb orb-blue" />
        <div className="ambient-orb orb-red" />
        <div className="ambient-orb orb-cobalt" />
      </div>
      {rippleKey > 0 ? <div key={rippleKey} className="theme-ripple" aria-hidden="true" /> : null}

      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        theme={theme}
        onToggleTheme={toggleTheme}
        services={services}
        onRefreshServices={refreshServices}
        provenance={provenance}
        onReset={handleReset}
      />

      <main className="relative z-10 flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 pt-3 pb-14">
        <TabErrorBoundary resetKey={activeTab}>
          <motion.div
            key={activeTab}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
          >
            {activeTab === "import" ? (
              <ImportScopePage
                repoInput={repoInput}
                onRepoInputChange={setRepoInput}
                onAnalyzeRepo={handleAnalyzeRepo}
                loadingRepo={loadingRepo}
                analysis={analysis}
                selectedPaths={selectedPaths}
                onTogglePath={handleTogglePath}
                onSetPaths={handleSetPaths}
                selectedSymbol={selectedSymbol}
                onSelectSymbol={setSelectedSymbol}
                targetRecs={targetRecs}
                selectedTarget={selectedTarget}
                onSelectTarget={setSelectedTarget}
                customTarget={customTarget}
                onCustomTargetChange={setCustomTarget}
                verificationMode={verificationMode}
                verificationNote={verificationNote}
                onGenerateIntelligence={() => handleGenerateIntelligence()}
                loadingIntel={loadingIntel}
              />
            ) : activeTab === "blast" ? (
              <BlastRadiusPage
                analysis={analysis}
                blast={blast}
                theme={theme}
                onContinue={() => setActiveTab("compat")}
              />
            ) : activeTab === "compat" ? (
              <CompatibilityPage
                intel={intel}
                onContinue={() => setActiveTab("plan")}
              />
            ) : activeTab === "plan" ? (
              <MigrationPlanPage
                intel={intel}
                scope={scope}
                m3Online={services.m3}
                sandboxEvents={sandboxEvents}
                sandboxRunning={sandboxRunning}
                onRunOptionalSandbox={handleRunOptionalSandbox}
                prototype={prototype}
                prototypeLoading={prototypeLoading}
                onGeneratePrototype={handleGeneratePrototype}
                onOpenLab={() => setActiveTab("lab")}
                onContinue={() => setActiveTab("tests_roi")}
              />
            ) : activeTab === "lab" ? (
              <LabPage
                scope={scope}
                intel={intel}
                m3Online={services.m3}
                m3Backend={services.m3Backend}
                sandboxEvents={sandboxEvents}
                sandboxRunning={sandboxRunning}
                onRunOptionalSandbox={handleRunOptionalSandbox}
                prototype={prototype}
                prototypeLoading={prototypeLoading}
                onGenerateCustomPrototype={handleGenerateCustomPrototype}
                onNotify={pushToast}
              />
            ) : (
              <TestsRoiPage
                intel={intel}
                preset={preset}
                onPresetChange={handlePresetChange}
                includeCosts={includeCosts}
                onIncludeCostsChange={setIncludeCosts}
                costForm={costForm}
                onCostFormChange={setCostForm}
                onRecalculate={() => handleGenerateIntelligence(preset)}
                loading={loadingIntel}
                theme={theme}
              />
            )}
          </motion.div>
        </TabErrorBoundary>
      </main>

      <div className="fixed bottom-5 right-5 z-40 flex flex-col items-end gap-2 max-w-sm">
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 14, scale: 0.94 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.94 }}
              className="pointer-events-auto"
            >
              <GlassBadge tone={t.tone} className="!py-2 !px-3.5 !text-xs shadow-lg">
                <span>{t.text}</span>
                <button
                  type="button"
                  onClick={() => setToasts((prev) => prev.filter((x) => x.id !== t.id))}
                  className="opacity-70 hover:opacity-100"
                >
                  <X size={12} />
                </button>
              </GlassBadge>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  );
}
