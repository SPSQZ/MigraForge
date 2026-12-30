import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  AlertTriangle,
  ArrowRight,
  Box,
  Braces,
  CheckCircle2,
  CircleDot,
  Clock3,
  GitBranch,
  Maximize2,
  Minimize2,
  RotateCcw,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";
import type { BlastRadiusReport, GraphEdge, GraphNode, RepositoryAnalysis, ThemeMode } from "../types";
import { GlassBadge, GlassButton, GlassCard, GlassIconButton } from "../components/Glass";

type LayoutMode = "layered" | "folder" | "grid";

function storageKey(repoId: string, mode: LayoutMode) {
  return `migraforge-node-pos:${repoId}:${mode}`;
}

function loadSavedPositions(repoId: string, mode: LayoutMode): Record<string, { x: number; y: number }> {
  try {
    const raw = localStorage.getItem(storageKey(repoId, mode));
    return raw ? (JSON.parse(raw) as Record<string, { x: number; y: number }>) : {};
  } catch {
    return {};
  }
}

function savePositions(repoId: string, mode: LayoutMode, nodes: Node[]) {
  try {
    const map: Record<string, { x: number; y: number }> = {};
    for (const n of nodes) {
      map[n.id] = { x: Math.round(n.position.x), y: Math.round(n.position.y) };
    }
    localStorage.setItem(storageKey(repoId, mode), JSON.stringify(map));
  } catch {
    // Ignore storage quota errors.
  }
}

function computeAutoPositions(
  displayNodes: GraphNode[],
  visibleEdges: GraphEdge[],
  selectedSet: Set<string>,
  directSet: Set<string>,
  indirectSet: Set<string>,
  mode: LayoutMode,
): Record<string, { x: number; y: number }> {
  const pos: Record<string, { x: number; y: number }> = {};
  const colW = 240;
  const rowH = 82;

  if (mode === "grid") {
    const cols = Math.max(3, Math.ceil(Math.sqrt(displayNodes.length)));
    displayNodes.forEach((n, idx) => {
      pos[n.id] = { x: 40 + (idx % cols) * colW, y: 40 + Math.floor(idx / cols) * rowH };
    });
    return pos;
  }

  if (mode === "folder") {
    const groups = new Map<string, GraphNode[]>();
    for (const n of displayNodes) {
      const key =
        n.node_type === "external"
          ? "External Packages"
          : n.id.includes("/")
            ? n.id.split("/")[0]
            : "(root)";
      const arr = groups.get(key) ?? [];
      arr.push(n);
      groups.set(key, arr);
    }
    let y = 36;
    for (const [, list] of [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      const cols = 4;
      list.forEach((n, idx) => {
        pos[n.id] = { x: 40 + (idx % cols) * colW, y: y + Math.floor(idx / cols) * rowH };
      });
      y += Math.ceil(list.length / cols) * rowH + 56;
    }
    return pos;
  }

  // "layered" — place callers at top, compute DAG depth for files, externals at bottom.
  const callers = displayNodes.filter(
    (n) => n.node_type === "file" && (directSet.has(n.id) || indirectSet.has(n.id)),
  );
  const externals = displayNodes.filter((n) => n.node_type === "external");
  const coreFiles = displayNodes.filter(
    (n) => n.node_type === "file" && !directSet.has(n.id) && !indirectSet.has(n.id),
  );

  const fileIds = new Set(coreFiles.map((n) => n.id));
  const outCount: Record<string, number> = {};
  const inCount: Record<string, number> = {};
  for (const n of coreFiles) {
    outCount[n.id] = 0;
    inCount[n.id] = 0;
  }
  for (const e of visibleEdges) {
    if (fileIds.has(e.source) && fileIds.has(e.target) && e.source !== e.target) {
      outCount[e.source] += 1;
      inCount[e.target] += 1;
    }
  }

  const topCore = coreFiles.filter((n) => inCount[n.id] === 0 && outCount[n.id] > 0);
  const midCore = coreFiles.filter((n) => !topCore.includes(n) && (outCount[n.id] > 0 || inCount[n.id] > 0));
  const leafCore = coreFiles.filter((n) => !topCore.includes(n) && !midCore.includes(n));

  let cursorY = 36;
  const maxCols = Math.max(4, Math.min(5, Math.ceil(Math.sqrt(displayNodes.length))));
  const placeRow = (list: GraphNode[]) => {
    if (list.length === 0) return;
    // Prioritize selected files together.
    const sorted = [...list].sort((a, b) => Number(selectedSet.has(b.id)) - Number(selectedSet.has(a.id)));
    sorted.forEach((n, idx) => {
      pos[n.id] = { x: 40 + (idx % maxCols) * colW, y: cursorY + Math.floor(idx / maxCols) * rowH };
    });
    cursorY += Math.ceil(sorted.length / maxCols) * rowH + 54;
  };

  placeRow(callers);
  placeRow(topCore);
  placeRow(midCore);
  placeRow(leafCore);
  placeRow(externals);
  return pos;
}

function BlastRadiusCanvas({
  analysis,
  blast,
  theme,
  onContinue,
}: {
  analysis: RepositoryAnalysis;
  blast: BlastRadiusReport;
  theme: ThemeMode;
  onContinue: () => void;
}) {
  const { fitView } = useReactFlow();
  const [fullscreen, setFullscreen] = useState(false);
  const [layoutMode, setLayoutMode] = useState<LayoutMode>("layered");
  const [showExternal, setShowExternal] = useState(true);
  const [showAssets, setShowAssets] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const [layoutVersion, setLayoutVersion] = useState(0);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && fullscreen) setFullscreen(false);
    };
    window.addEventListener("keydown", onKey);
    if (fullscreen) {
      const prev = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      return () => {
        window.removeEventListener("keydown", onKey);
        document.body.style.overflow = prev;
      };
    }
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const selectedSet = useMemo(() => new Set(blast.selected_paths), [blast.selected_paths]);
  const directSet = useMemo(() => new Set(blast.direct_dependents), [blast.direct_dependents]);
  const indirectSet = useMemo(() => new Set(blast.indirect_dependents), [blast.indirect_dependents]);

  const { filteredNodes, filteredEdges } = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const rawNodes = analysis.dependency_graph.nodes;
    const rawEdges = analysis.dependency_graph.edges;

    const connected = new Set<string>();
    for (const e of rawEdges) {
      connected.add(e.source);
      connected.add(e.target);
    }

    const kept = rawNodes.filter((n) => {
      if (!showExternal && n.node_type === "external") return false;
      if (!showAssets && n.node_type === "file" && /\.(html?|css|scss|md|txt|json|yml|yaml|ico)$/i.test(n.id)) {
        return false;
      }
      if (q && !n.id.toLowerCase().includes(q) && !n.label.toLowerCase().includes(q)) return false;
      return connected.has(n.id) || selectedSet.has(n.id);
    });

    const finalNodes = kept.length > 0 ? kept : rawNodes.slice(0, 18);
    const idSet = new Set(finalNodes.map((n) => n.id));
    const finalEdges = rawEdges.filter((e) => idSet.has(e.source) && idSet.has(e.target));
    return { filteredNodes: finalNodes, filteredEdges: finalEdges };
  }, [analysis.dependency_graph, showExternal, showAssets, searchQuery, selectedSet]);

  // Direct neighbor set for click-to-focus highlighting.
  const focusNeighbors = useMemo(() => {
    if (!focusedId) return null;
    const s = new Set<string>([focusedId]);
    for (const e of filteredEdges) {
      if (e.source === focusedId) s.add(e.target);
      if (e.target === focusedId) s.add(e.source);
    }
    return s;
  }, [focusedId, filteredEdges]);

  // Recompute positions when repo, layout, filters, or explicit reset change.
  const positionMap = useMemo(() => {
    const auto = computeAutoPositions(
      filteredNodes,
      filteredEdges,
      selectedSet,
      directSet,
      indirectSet,
      layoutMode,
    );
    const saved = layoutVersion === -1 ? {} : loadSavedPositions(analysis.repo_id, layoutMode);
    return { ...auto, ...saved };
  }, [analysis.repo_id, filteredNodes, filteredEdges, selectedSet, directSet, indirectSet, layoutMode, layoutVersion]);

  useEffect(() => {
    const dark = theme === "dark";
    const styleFor = (kind: "selected" | "direct" | "indirect" | "external" | "other", dimmed: boolean, focused: boolean) => {
      const base = {
        borderRadius: 9999,
        padding: "8px 14px",
        fontSize: 11,
        fontWeight: 700,
        maxWidth: 210,
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: "nowrap" as const,
        opacity: dimmed ? 0.24 : 1,
        transition: "opacity 180ms ease, box-shadow 180ms ease",
        border: focused ? "2px solid #ffffff" : "1px solid rgba(255,255,255,0.55)",
      };
      if (kind === "selected") {
        return {
          ...base,
          color: "#ffffff",
          background: "linear-gradient(115deg, #d92d3a 0%, #ff6b2b 58%, #ff9f1c 100%)",
          boxShadow: focused
            ? "0 0 0 4px rgba(255,159,28,0.45), 0 12px 26px -6px rgba(255,107,43,0.7)"
            : "0 10px 22px -6px rgba(255,107,43,0.58)",
        };
      }
      if (kind === "direct") {
        return {
          ...base,
          color: dark ? "#fecaca" : "#991b1b",
          background: dark ? "rgba(230,57,70,0.28)" : "rgba(254,226,226,0.94)",
          border: "1.5px solid rgba(230,57,70,0.78)",
        };
      }
      if (kind === "indirect") {
        return {
          ...base,
          color: dark ? "#bfdbfe" : "#1e40af",
          background: dark ? "rgba(37,99,235,0.28)" : "rgba(219,234,254,0.94)",
          border: "1.5px solid rgba(37,99,235,0.68)",
        };
      }
      if (kind === "external") {
        return {
          ...base,
          color: dark ? "#fdba74" : "#9a3412",
          background: dark ? "rgba(249,115,22,0.18)" : "rgba(255,237,213,0.94)",
          border: "1.5px dashed rgba(249,115,22,0.75)",
        };
      }
      return {
        ...base,
        color: dark ? "#e2e8f0" : "#334155",
        background: dark ? "rgba(30,41,59,0.86)" : "rgba(255,255,255,0.92)",
        border: `1px solid ${dark ? "rgba(255,255,255,0.24)" : "rgba(15,23,42,0.18)"}`,
      };
    };

    const nextNodes: Node[] = filteredNodes.map((n) => {
      const kind =
        n.node_type === "external"
          ? "external"
          : selectedSet.has(n.id)
            ? "selected"
            : directSet.has(n.id)
              ? "direct"
              : indirectSet.has(n.id)
                ? "indirect"
                : "other";
      const dimmed = focusNeighbors !== null && !focusNeighbors.has(n.id);
      const shortLabel =
        n.node_type === "external"
          ? `pkg: ${n.label}`
          : n.label.split("/").slice(-2).join("/");
      return {
        id: n.id,
        draggable: true,
        data: { label: <span title={n.id}>{shortLabel}</span> },
        position: positionMap[n.id] ?? { x: 40, y: 40 },
        style: styleFor(kind, dimmed, focusedId === n.id),
      };
    });

    const nextEdges: Edge[] = filteredEdges.map((e, idx) => {
      const id = `e-${idx}-${e.source}-${e.target}`;
      const hitsSelected = selectedSet.has(e.target) || selectedSet.has(e.source);
      const hitsFocus = focusedId !== null && (e.source === focusedId || e.target === focusedId);
      const dimmed = focusedId !== null && !hitsFocus;
      const isHovered = hoveredEdgeId === id;
      const stroke = hitsFocus
        ? "#38bdf8"
        : hitsSelected
          ? e.relation === "depends_on"
            ? "#ff6b2b"
            : "#e63946"
          : "#3b82f6";
      const showLabel = isHovered || hitsFocus || e.relation !== "depends_on";
      return {
        id,
        source: e.source,
        target: e.target,
        label: showLabel ? e.relation : undefined,
        animated: hitsFocus || (hitsSelected && !dimmed && e.relation !== "depends_on"),
        style: {
          stroke,
          strokeWidth: hitsFocus || isHovered ? 2.6 : hitsSelected ? 1.8 : 1.3,
          opacity: dimmed ? 0.14 : 0.92,
        },
        labelStyle: {
          fill: dark ? "#e2e8f0" : "#1e293b",
          fontSize: 9.5,
          fontWeight: 600,
        },
        labelBgStyle: {
          fill: dark ? "rgba(15, 23, 42, 0.88)" : "rgba(255, 255, 255, 0.90)",
          fillOpacity: 1,
        },
        labelBgPadding: [6, 3],
        markerEnd: { type: MarkerType.ArrowClosed, color: stroke },
      };
    });

    setNodes(nextNodes);
    setEdges(nextEdges);
  }, [
    filteredNodes,
    filteredEdges,
    positionMap,
    selectedSet,
    directSet,
    indirectSet,
    focusNeighbors,
    focusedId,
    hoveredEdgeId,
    theme,
    setNodes,
    setEdges,
  ]);

  const handleNodeDragStop = useCallback(
    (_ev: unknown, _node: Node, allNodes: Node[]) => {
      savePositions(analysis.repo_id, layoutMode, allNodes);
    },
    [analysis.repo_id, layoutMode],
  );

  const handleResetLayout = () => {
    try {
      localStorage.removeItem(storageKey(analysis.repo_id, layoutMode));
    } catch {
      // Ignore.
    }
    setFocusedId(null);
    setLayoutVersion((v) => (v === -1 ? -2 : -1));
    window.setTimeout(() => fitView({ padding: 0.16, duration: 300 }), 80);
  };

  useEffect(() => {
    const t = window.setTimeout(() => fitView({ padding: 0.14, duration: 220 }), 90);
    return () => window.clearTimeout(t);
  }, [fullscreen, layoutMode, fitView]);

  const focusedNode = useMemo(
    () => (focusedId ? analysis.dependency_graph.nodes.find((n) => n.id === focusedId) : null),
    [focusedId, analysis.dependency_graph.nodes],
  );
  const focusedIn = useMemo(
    () => (focusedId ? filteredEdges.filter((e) => e.target === focusedId).length : 0),
    [focusedId, filteredEdges],
  );
  const focusedOut = useMemo(
    () => (focusedId ? filteredEdges.filter((e) => e.source === focusedId).length : 0),
    [focusedId, filteredEdges],
  );

  const riskTone =
    blast.risk_level === "High" ? "red" : blast.risk_level === "Medium" ? "orange" : "pass";

  const graphControls = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="glass-capsule inline-flex items-center gap-1 px-2.5 py-1 text-xs">
        <Search size={12} className="text-[var(--ink-soft)]" />
        <input
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Filter node..."
          className="bg-transparent outline-none w-24 sm:w-28 text-xs text-[var(--ink)] placeholder:text-[var(--ink-soft)]"
        />
      </div>

      {(["layered", "folder", "grid"] as LayoutMode[]).map((mode) => (
        <button
          key={mode}
          type="button"
          onClick={() => {
            setLayoutMode(mode);
            setLayoutVersion((v) => Math.max(0, v) + 1);
          }}
          className={`glass-badge cursor-pointer capitalize ${
            layoutMode === mode ? "glass-badge-orange ring-1 ring-orange-400/40" : "glass-badge-blue opacity-75"
          }`}
        >
          {mode}
        </button>
      ))}

      <button
        type="button"
        onClick={() => setShowExternal((v) => !v)}
        className={`glass-badge cursor-pointer ${showExternal ? "glass-badge-orange" : "glass-badge-blue opacity-55"}`}
      >
        External
      </button>
      <button
        type="button"
        onClick={() => setShowAssets((v) => !v)}
        className={`glass-badge cursor-pointer ${showAssets ? "glass-badge-pass" : "glass-badge-blue opacity-55"}`}
      >
        HTML/CSS
      </button>
      <GlassIconButton
        className="!w-8 !h-8 !rounded-xl"
        onClick={handleResetLayout}
        title="Reset node layout"
      >
        <RotateCcw size={13} />
      </GlassIconButton>
      <GlassIconButton
        className="!w-8 !h-8 !rounded-xl"
        onClick={() => setFullscreen((v) => !v)}
        title={fullscreen ? "Exit fullscreen (Esc)" : "Expand fullscreen"}
      >
        {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
      </GlassIconButton>
    </div>
  );

  const canvasElement = (
    <div
      className={`glass-pane relative w-full overflow-hidden ${
        fullscreen ? "h-[calc(100vh-116px)]" : "h-[500px]"
      }`}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodesDraggable
        onNodeDragStop={handleNodeDragStop}
        onNodeClick={(_ev, node) => setFocusedId((cur) => (cur === node.id ? null : node.id))}
        onPaneClick={() => setFocusedId(null)}
        onEdgeMouseEnter={(_ev, edge) => setHoveredEdgeId(edge.id)}
        onEdgeMouseLeave={() => setHoveredEdgeId(null)}
        fitView
        fitViewOptions={{ padding: 0.14 }}
        proOptions={{ hideAttribution: true }}
      >
        <Background
          color={theme === "dark" ? "rgba(148,163,184,0.20)" : "rgba(37,99,235,0.16)"}
          gap={22}
        />
        <Controls showInteractive={false} />
        {(fullscreen || nodes.length > 12) ? (
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => {
              if (selectedSet.has(n.id)) return "#ff6b2b";
              if (directSet.has(n.id)) return "#e63946";
              if (indirectSet.has(n.id)) return "#2563eb";
              if (n.id.startsWith("ext:")) return "#f59e0b";
              return theme === "dark" ? "#64748b" : "#94a3b8";
            }}
            maskColor={theme === "dark" ? "rgba(8,10,15,0.62)" : "rgba(238,241,247,0.62)"}
          />
        ) : null}
      </ReactFlow>

      {/* Floating node inspector pill when a node is clicked */}
      {focusedNode ? (
        <div className="absolute top-3 left-3 z-20 glass-capsule px-3.5 py-2 flex items-center gap-3 max-w-[90%]">
          <div className="min-w-0">
            <div className="text-xs font-bold font-mono truncate">{focusedNode.id}</div>
            <div className="text-[10px] text-[var(--ink-soft)]">
              {focusedNode.node_type === "external" ? "External dependency" : focusedNode.language} ·{" "}
              {focusedIn} incoming · {focusedOut} outgoing
            </div>
          </div>
          <button
            type="button"
            onClick={() => setFocusedId(null)}
            className="opacity-70 hover:opacity-100"
            title="Clear focus"
          >
            <X size={13} />
          </button>
        </div>
      ) : (
        <div className="absolute top-3 left-3 z-10 pointer-events-none glass-badge glass-badge-blue !text-[10px] opacity-85">
          Drag nodes to rearrange · Click a node to isolate links
        </div>
      )}
    </div>
  );

  if (fullscreen) {
    return createPortal(
      <div className="fixed inset-0 z-[100] p-4 sm:p-5 flex flex-col gap-3 bg-[var(--bg-a)]">
        <div className="glass-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="font-extrabold text-sm">
              Dependency &amp; Blast Radius Map
            </span>
            <GlassBadge tone={riskTone}>
              {blast.risk_level} · {blast.risk_score.toFixed(0)}/100
            </GlassBadge>
            <span className="text-xs text-[var(--ink-soft)]">
              {nodes.length} nodes · {edges.length} edges
            </span>
          </div>
          {graphControls}
        </div>
        {canvasElement}
      </div>,
      document.body,
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <GlassCard className="lg:col-span-8 p-4 space-y-3">
        <div className="flex flex-col gap-2.5 px-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-bold text-base">Multi-Language Dependency &amp; Blast Radius</h2>
              <p className="text-xs text-[var(--ink-soft)]">
                {nodes.length} node(s) · {edges.length} edge(s) across{" "}
                {analysis.primary_language || "repository"} (positions auto-save per layout).
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <GlassBadge tone="orange">Scope / External</GlassBadge>
              <GlassBadge tone="red">Direct</GlassBadge>
              <GlassBadge tone="blue">Indirect</GlassBadge>
            </div>
          </div>
          {graphControls}
        </div>
        {canvasElement}
      </GlassCard>

      <GlassCard className="lg:col-span-4 p-5 space-y-4 flex flex-col justify-between">
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-base">Blast Radius Summary</h3>
            <GlassBadge tone={riskTone}>
              <AlertTriangle size={12} />
              {blast.risk_level} Risk
            </GlassBadge>
          </div>

          <div className="glass-pane p-4 space-y-2">
            <div className="flex items-baseline justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-soft)]">
                Risk Score
              </span>
              <span className="text-3xl font-extrabold tabular-nums">
                {blast.risk_score.toFixed(0)}
                <span className="text-sm font-semibold text-[var(--ink-soft)]"> / 100</span>
              </span>
            </div>
            <div className="h-3 rounded-full bg-black/10 dark:bg-white/10 overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${Math.min(100, Math.max(4, blast.risk_score))}%`,
                  background:
                    blast.risk_level === "High"
                      ? "linear-gradient(90deg, #e63946, #ff4757)"
                      : "linear-gradient(90deg, #ff6b2b, #ffae34)",
                }}
              />
            </div>
            <p className="text-xs text-[var(--ink-muted)] pt-1">{blast.summary}</p>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div className="glass-pane p-3">
              <div className="text-[10px] font-semibold text-[var(--ink-soft)]">Scope</div>
              <div className="text-xl font-extrabold text-[var(--accent-orange)]">
                {blast.selected_paths.length}
              </div>
            </div>
            <div className="glass-pane p-3">
              <div className="text-[10px] font-semibold text-[var(--ink-soft)]">Direct</div>
              <div className="text-xl font-extrabold text-[var(--accent-red)]">
                {blast.direct_dependents.length}
              </div>
            </div>
            <div className="glass-pane p-3">
              <div className="text-[10px] font-semibold text-[var(--ink-soft)]">Indirect</div>
              <div className="text-xl font-extrabold text-[var(--accent-blue)]">
                {blast.indirect_dependents.length}
              </div>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-soft)]">
              Affected Files
            </div>
            <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto">
              {blast.direct_dependents.length === 0 && blast.indirect_dependents.length === 0 ? (
                <span className="text-xs text-[var(--ink-muted)]">
                  All dependents are inside your selected scope (or none detected statically).
                </span>
              ) : (
                <>
                  {blast.direct_dependents.map((d) => (
                    <GlassBadge key={d} tone="red">
                      {d.split("/").slice(-1)[0]}
                    </GlassBadge>
                  ))}
                  {blast.indirect_dependents.map((d) => (
                    <GlassBadge key={d} tone="blue">
                      {d.split("/").slice(-1)[0]}
                    </GlassBadge>
                  ))}
                </>
              )}
            </div>
          </div>
        </div>

        <GlassButton variant="primary" onClick={onContinue} className="w-full">
          View Compatibility &amp; Blockers
          <ArrowRight size={16} />
        </GlassButton>
      </GlassCard>
    </div>
  );
}

function MigrationExperimentDashboard() {
  const comparisonRows = [
    ["Execution Time", "680 s", "120 s", "38 ms", "110 ms"],
    ["Peak RAM", "260 MB", "45 MB", "90 MB", "60 MB"],
    ["Functional Tests", "100%", "100%", "100%", "99% ▲"],
    ["Effort / Risk", "—", "Med / Low", "Low / Low", "High / High"],
  ];

  return (
    <div className="experiment-shell">
      <section className="experiment-metrics" aria-label="Migration experiment status">
        <article className="experiment-metric">
          <div className="experiment-metric-title">
            <GitBranch size={14} />
            <span>Active Status</span>
          </div>
          <strong>data_processing/.&nbsp;&nbsp;parser.py</strong>
          <p>2 modules selected · Intetl . in-memory. pytest · gRPC</p>
        </article>
        <article className="experiment-metric">
          <div className="experiment-metric-title">
            <ShieldCheck size={14} />
            <span>Blast Radius</span>
          </div>
          <strong>3</strong>
          <p>3 direct · 4 indirect · 12 tests impacted</p>
        </article>
        <article className="experiment-metric">
          <div className="experiment-metric-title">
            <Box size={14} />
            <span>Verified Replacements</span>
          </div>
          <strong>4 <span>/ 4</span></strong>
          <p>Pandas → Polars / Gota · NumPy → ndarray</p>
        </article>
        <article className="experiment-metric experiment-metric-accent">
          <div className="experiment-metric-title">
            <ShieldCheck size={14} />
            <span>Top Recommendation</span>
          </div>
          <strong>Rust (PyO3) <span>◎</span></strong>
          <p>71× faster · 73% less RAM · 100% pass</p>
        </article>
      </section>

      <section className="experiment-grid">
        <article className="experiment-card architecture-card">
          <div className="experiment-card-heading">
            <div>
              <h2>Architecture &amp; Blast Radius Graph</h2>
              <p>MODER Flow (carry 3 · 1 &amp; 12 repo changes / imports (Monitor 1)</p>
            </div>
            <div className="architecture-legend">
              <span><i className="legend-selected" />Selected</span>
              <span><i className="legend-affected" />Affected</span>
              <span><i className="legend-unchanged" />Unchanged</span>
            </div>
          </div>

          <div className="architecture-content">
            <div className="architecture-column">
              <span className="architecture-column-title">UPSTREAM MODULES</span>
              <div className="architecture-nodes">
                <div className="architecture-node node-muted">
                  <strong>api/routes.py</strong>
                  <span>unchanged (Python)</span>
                </div>
                <div className="architecture-node node-muted">
                  <strong>auth/service.py</strong>
                  <span>unchanged (Python)</span>
                </div>
                <p className="node-footer">Pandas · 2 d2 variants/communication support</p>
              </div>
            </div>

            <div className="architecture-flow">
              <span />
              <div className="architecture-node node-selected">
                <span>TARGET SCOPE</span>
                <strong>data_processing/<br />parser.py</strong>
                <small>Python → Rust / Go</small>
              </div>
              <span />
            </div>

            <div className="architecture-column">
              <span className="architecture-column-title">MIGRATION SCOPE</span>
              <div className="architecture-nodes">
                <div className="architecture-node node-mutating node-orange">
                  <strong>utils/parser.py</strong>
                  <span>Direct dependency</span>
                </div>
              </div>
              <span className="architecture-column-title second-title">AFFECTED COMPONENTS</span>
              <div className="architecture-nodes">
                <div className="architecture-node node-mutating node-orange">
                  <strong>tests/test_sf1.py</strong>
                  <span>Impacted contract</span>
                </div>
              </div>
            </div>
          </div>
        </article>

        <article className="experiment-card replacement-card">
          <div className="experiment-card-heading">
            <div>
              <h2>Dependency Replacement Engine</h2>
              <p>Verified candidate mappings (Marker 2)</p>
            </div>
          </div>
          <table className="replacement-table">
            <thead>
              <tr>
                <th>Source</th>
                <th>Rust Candidate</th>
                <th>Go Candidate</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr><td>pandas</td><td>polars</td><td>gota</td><td><b>95% match</b></td></tr>
              <tr><td>numpy</td><td>ndarray</td><td>gonum</td><td><b>92% match</b></td></tr>
              <tr><td>requests</td><td>reqwest</td><td>net/http</td><td><b>100% match</b></td></tr>
              <tr><td>pillow</td><td>image</td><td>imaging</td><td><b>88% match</b></td></tr>
            </tbody>
          </table>
        </article>

        <article className="experiment-card comparison-card">
          <div className="experiment-card-heading">
            <div>
              <h2>Multi-Target Comparison Matrix</h2>
              <p>Controlled equivalent workloads (illustrative data)</p>
            </div>
            <div className="replacement-pills">
              <span>Pythent → Talk?</span>
            </div>
          </div>
          <table className="comparison-table">
            <thead>
              <tr><th>Metric</th><th>Python Baseline</th><th>Rust</th><th>Go</th><th>C++</th></tr>
            </thead>
            <tbody>
              {comparisonRows.map((row) => (
                <tr key={row[0]}>
                  {row.map((cell, index) => (
                    <td key={`${row[0]}-${index}`} className={index === 0 ? "metric-name" : index === 2 ? "metric-rust" : index === 4 ? "metric-cpp" : ""}>
                      {index === 0 ? <>{row[0].includes("Execution") ? <Clock3 size={12} /> : row[0].includes("RAM") ? <Braces size={12} /> : row[0].includes("Functional") ? <CircleDot size={12} /> : <CircleDot size={12} />}{cell}</> : cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="experiment-success">
            <CheckCircle2 size={12} />
            <span>Rust preserved full test parity at lower status risk</span>
          </div>
        </article>

        <article className="experiment-card code-card">
          <div className="experiment-card-heading code-heading">
            <div>
              <h2>Monaco Code Diff &amp; SSE Console</h2>
            </div>
            <span className="live-status"><i />Live stream connected</span>
          </div>
          <div className="code-diff">
            <pre><code><span>ORIGINAL · parser.py</span>{`\n def total(numbers):\n  return sum(numbers)`}</code></pre>
            <pre><code><span>VARIANT · lab.rs (PyO3)</span>{`\n fn total(nums: Vec<PyO3>) -> f64 {\n  nums.iter().map(|x| x).sum()`}</code></pre>
          </div>
          <pre className="sse-console"><code><span>[Sandbox Execution Log (Rustup 3.5s)</span>{`\nRUN  ·  Workspace isolated without modifying source repo\nBUILT ·  Compiling Rust target with PyO3 + maturin\nPASS  ·  Functional validation: 100% parity (26/26 tests)`}</code></pre>
        </article>
      </section>
    </div>
  );
}

export function BlastRadiusPage({
  analysis,
  blast,
  theme,
  onContinue,
}: {
  analysis: RepositoryAnalysis | null;
  blast: BlastRadiusReport | null;
  theme: ThemeMode;
  onContinue: () => void;
}) {
  if (!analysis || !blast) {
    return <MigrationExperimentDashboard />;
  }

  return (
    <ReactFlowProvider>
      <BlastRadiusCanvas analysis={analysis} blast={blast} theme={theme} onContinue={onContinue} />
    </ReactFlowProvider>
  );
}
