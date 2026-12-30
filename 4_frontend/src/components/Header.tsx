import {
  CheckSquare,
  FlaskConical,
  FolderGit2,
  GitBranch,
  Map,
  Power,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import type { ProvenanceMode, ServiceStatus, TabId, ThemeMode } from "../types";
import { GlassBadge, GlassIconButton, GlassTabs, GlassToggle } from "./Glass";

const TABS: Array<{ id: TabId; label: string; icon: React.ReactNode }> = [
  { id: "import", label: "Analyze & Scope", icon: <FolderGit2 size={14} /> },
  { id: "blast", label: "Architecture", icon: <GitBranch size={14} /> },
  { id: "compat", label: "Compatibility", icon: <ShieldAlert size={14} /> },
  { id: "plan", label: "Migration Plan", icon: <Map size={14} /> },
  { id: "tests_roi", label: "Tests & ROI", icon: <CheckSquare size={14} /> },
  { id: "lab", label: "Lab & Export", icon: <FlaskConical size={14} /> },
];

export function Header({
  activeTab,
  onTabChange,
  theme,
  onToggleTheme,
  services,
  onRefreshServices,
  provenance,
  onReset,
}: {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  theme: ThemeMode;
  onToggleTheme: () => void;
  services: ServiceStatus;
  onRefreshServices: () => void;
  provenance: ProvenanceMode;
  onReset: () => void;
}) {
  return (
    <header className="sticky top-0 z-30 pt-3 pb-2 px-4 sm:px-6">
      <div className="max-w-7xl mx-auto h-[62px] flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between px-3 rounded-lg border border-[var(--glass-edge-outer)] bg-[var(--glass-card-bg)] backdrop-blur-xl">
        <div className="flex items-center justify-between lg:justify-start gap-4">
          <div className="flex items-center gap-3">
            <div
              className="w-8 h-8 rounded-lg flex items-center justify-center font-extrabold text-white text-xs shrink-0"
              style={{
                background: "linear-gradient(135deg, #d92d3a 0%, #ff6b2b 58%, #2563eb 100%)",
                boxShadow:
                  "0 10px 22px -8px rgba(255,107,43,0.6), inset 0 2px 3px rgba(255,255,255,0.55)",
              }}
            >
              ME
            </div>
            <div>
              <div className="font-extrabold tracking-tight text-[13px] leading-none">Migration Experiment</div>
              <div className="text-[8px] text-[var(--ink-muted)] mt-1">repo: same-analytics-api (Python 3.11)</div>
            </div>
          </div>

          <div className="flex lg:hidden items-center gap-2">
            <GlassToggle
              variant="theme"
              checked={theme === "dark"}
              onChange={onToggleTheme}
              ariaLabel="Toggle light or dark theme"
            />
            <GlassIconButton onClick={onRefreshServices} title="Refresh service status">
              <RefreshCw size={16} />
            </GlassIconButton>
          </div>
        </div>

        <div className="flex justify-center">
          <GlassTabs tabs={TABS} active={activeTab} onChange={onTabChange} />
        </div>

        <div className="hidden lg:flex items-center gap-2.5">
          {provenance === "estimated" ? (
            <GlassBadge tone="blue">STATIC INTEL</GlassBadge>
          ) : provenance === "live" ? (
            <GlassBadge tone="pass">ANALYZED</GlassBadge>
          ) : provenance === "synthetic" ? (
            <GlassBadge tone="orange">SYNTHETIC</GlassBadge>
          ) : (
            <GlassBadge tone="blue">READY</GlassBadge>
          )}
          <GlassToggle
            variant="theme"
            checked={theme === "dark"}
            onChange={onToggleTheme}
            ariaLabel="Toggle light or dark theme"
          />
          <GlassIconButton onClick={onRefreshServices} title="Refresh connection status">
            <RefreshCw size={16} />
          </GlassIconButton>
          <GlassIconButton onClick={onReset} title="Reset workspace">
            <Power size={17} />
          </GlassIconButton>
        </div>
      </div>
    </header>
  );
}
