/**
 * Live graph map: the compiled LangGraph drawn as a route map (React Flow + dagre).
 * Node and edge visuals are driven only by RunState, so the map works the same
 * for a live run, a replayed stream, or a snapshot restored after refresh.
 */
import { graphlib, layout as dagreLayout } from "@dagrejs/dagre";
import {
  BaseEdge,
  Handle,
  Position,
  ReactFlow,
  getBezierPath,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  useReactFlow,
  useViewportStore,
} from "@xyflow/react";
import { Check, Pause as PauseIcon } from "lucide-react";
import { memo, useEffect, useMemo } from "react";
import type { RunState } from "../api/runReducer";
import type { GraphJson } from "../api/types";
import { cn } from "../lib/utils";

type NodeStatus = "idle" | "active" | "done" | "paused";
interface ScoutNodeData extends Record<string, unknown> {
  label: string;
  status: NodeStatus;
  terminal: boolean;
  badge?: string;
  batches?: { done: number; total: number };
}
interface ScoutEdgeData extends Record<string, unknown> {
  conditional: boolean;
  travelled: boolean;
}

const W = 150;
const H = 34;

const ScoutNode = memo(function ScoutNode({ data }: NodeProps<Node<ScoutNodeData>>) {
  const { label, status, terminal, badge, batches } = data;
  return (
    <div
      className={cn(
        "relative flex items-center justify-center gap-1.5 border text-center text-[13px] font-medium",
        terminal ? "h-7 w-[84px] rounded-full text-[12px]" : "h-[34px] w-[150px] rounded-[10px]",
        status === "idle" && "border-border bg-surface text-muted",
        status === "done" && "border-teal/60 bg-surface text-ink",
        status === "active" && "node-active border-signal bg-surface text-ink",
        status === "paused" && "border-competitive bg-surface text-ink ring-2 ring-competitive/50",
      )}
    >
      <Handle type="target" position={Position.Top} className="!h-1 !w-1 !border-0 !bg-transparent" />
      {status === "done" && <Check size={12} className="text-teal" aria-hidden />}
      {status === "paused" && <PauseIcon size={12} className="text-competitive" aria-hidden />}
      <span>{label}</span>
      {badge && (
        <span className="num absolute -right-2 -top-2.5 rounded-full border border-border bg-surface-2 px-1.5 text-[10px] text-ink">
          {badge}
        </span>
      )}
      {batches && batches.total > 0 && (
        <span className="absolute -bottom-2.5 left-1/2 flex -translate-x-1/2 gap-0.5" aria-hidden>
          {Array.from({ length: Math.min(batches.total, 10) }, (_, i) => (
            <span
              key={i}
              className={cn(
                "h-2 w-3 rounded-sm border border-border",
                i < batches.done ? "bg-signal" : "bg-surface-2",
              )}
            />
          ))}
        </span>
      )}
      <Handle type="source" position={Position.Bottom} className="!h-1 !w-1 !border-0 !bg-transparent" />
    </div>
  );
});

function RouteEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
}: EdgeProps<Edge<ScoutEdgeData>>) {
  // Loop-back edges (target above source: broaden -> search, tools -> agent,
  // clarify -> intake) are drawn as a side arc instead of a curve that dips
  // below the source node and doubles back.
  const loop = targetY < sourceY;
  const bulge = Math.max(70, Math.abs(sourceY - targetY) * 0.35);
  const path = loop
    ? `M ${sourceX} ${sourceY} C ${sourceX - bulge} ${sourceY + 30}, ${targetX - bulge} ${targetY - 30}, ${targetX} ${targetY}`
    : getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })[0];
  const travelled = !!data?.travelled;
  return (
    <>
      <BaseEdge
        id={`${id}-base`}
        path={path}
        style={{
          stroke: "var(--border)",
          strokeWidth: 1.5,
          strokeDasharray: data?.conditional ? "5 4" : undefined,
        }}
      />
      {travelled && (
        <path
          d={path}
          fill="none"
          className="edge-travelled"
          style={{ stroke: "var(--signal)", strokeWidth: 2 }}
        />
      )}
    </>
  );
}

const nodeTypes = { scout: ScoutNode };
const FIT = { padding: { top: 0.04, left: 0.04, right: 0.04, bottom: 0.1 }, maxZoom: 1.15 };
const edgeTypes = { route: RouteEdge };

function layout(graph: GraphJson) {
  const g = new graphlib.Graph();
  g.setGraph({ rankdir: "TB", nodesep: 18, ranksep: 26, marginx: 6, marginy: 6 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const n of graph.nodes) {
    const terminal = n.id.startsWith("__");
    g.setNode(n.id, { width: terminal ? 84 : W, height: terminal ? 28 : H });
  }
  for (const e of graph.edges) g.setEdge(e.source, e.target);
  dagreLayout(g);
  return (id: string) => g.node(id) as { x: number; y: number; width: number; height: number };
}

function nodeStatus(id: string, s: RunState): NodeStatus {
  const pausedNode =
    s.pause?.type === "clarify" ? "clarify" : s.pause?.type === "approve_plan" ? "approve_plan" : null;
  if (s.status === "paused" && id === pausedNode) return "paused";
  if (s.active.includes(id)) return "active";
  if (id === "__start__") return s.lastId > 0 || s.done.length ? "done" : "idle";
  if (id === "__end__") return s.status === "done" ? "done" : "idle";
  return s.done.includes(id) ? "done" : "idle";
}

function badgeFor(id: string, s: RunState): string | undefined {
  const v = s.visits[id] ?? 0;
  if (id === "broaden" && v > 0) return `retry ${v}/2`;
  if (id === "clarify" && v > 0) return `round ${v}/2`;
  if (id === "fetch_agent" && (s.visits.broaden ?? 0) > 0) return `round ${(s.visits.broaden ?? 0) + 1}`;
  return undefined;
}

export function GraphMap({ graph, state }: { graph: GraphJson; state: RunState }) {
  const pos = useMemo(() => layout(graph), [graph]);
  const travelled = useMemo(() => new Set(state.travelled), [state.travelled]);

  const nodes: Node<ScoutNodeData>[] = graph.nodes.map((n) => {
    const p = pos(n.id);
    const terminal = n.id.startsWith("__");
    return {
      id: n.id,
      type: "scout",
      position: { x: p.x - p.width / 2, y: p.y - p.height / 2 },
      // Sizes are known from the dagre layout. Passing them means React Flow shows the
      // nodes without a measure-and-update round trip (this map is read-only).
      width: p.width,
      height: p.height,
      draggable: false,
      data: {
        label: terminal ? (n.id === "__start__" ? "Start" : "Finish") : n.label,
        status: nodeStatus(n.id, state),
        terminal,
        badge: badgeFor(n.id, state),
        batches:
          n.id === "analyze_batch"
            ? { done: state.counters.batches_done, total: state.counters.batches_total }
            : undefined,
      },
    };
  });
  const edges: Edge<ScoutEdgeData>[] = graph.edges.map((e, i) => ({
    id: `${e.source}-${e.target}-${i}`,
    source: e.source,
    target: e.target,
    type: "route",
    data: {
      conditional: e.conditional,
      travelled:
        travelled.has(`${e.source}->${e.target}`) ||
        (e.source === "__start__" && state.done.includes("intake")) ||
        (e.target === "__end__" && state.status === "done"),
    },
  }));

  return (
    <div className="h-full w-full" aria-hidden>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={FIT}
        minZoom={0.3}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        zoomOnDoubleClick={false}
        panOnDrag={false}
        preventScrolling={false}
        proOptions={{ hideAttribution: true }}
        style={{ background: "transparent" }}
      >
        <FitOnResize />
      </ReactFlow>
    </div>
  );
}

/** Re-fit whenever the panel changes size (fitView alone only runs on first render). */
function FitOnResize() {
  const { fitView } = useReactFlow();
  const width = useViewportStore((s) => s.width);
  const height = useViewportStore((s) => s.height);
  useEffect(() => {
    if (width && height) void fitView(FIT);
  }, [width, height, fitView]);
  return null;
}

/** Text alternative for the map (screen readers) and compact stepper (mobile). */
const STAGES: { label: string; nodes: string[] }[] = [
  { label: "Read", nodes: ["intake"] },
  { label: "Clarify", nodes: ["clarify"] },
  { label: "Plan", nodes: ["plan_search", "approve_plan"] },
  { label: "Search", nodes: ["fetch_agent", "tools", "collect_postings", "broaden"] },
  { label: "Analyse", nodes: ["compute_stats", "analyze_batch", "merge_skills", "assess_outlook"] },
  { label: "Brief", nodes: ["write_brief", "render_markdown", "save_preferences"] },
];

export function GraphStepper({ state }: { state: RunState }) {
  return (
    <ol className="relative flex gap-1 overflow-x-auto pb-1" aria-label="Agent progress">
      {STAGES.map((st) => {
        const statuses = st.nodes.map((n) => nodeStatus(n, state));
        const status: NodeStatus = statuses.includes("paused")
          ? "paused"
          : statuses.includes("active")
            ? "active"
            : statuses.includes("done")
              ? "done"
              : "idle";
        return (
          <li
            key={st.label}
            aria-current={status === "active" ? "step" : undefined}
            className={cn(
              "flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-xs",
              status === "idle" && "border-border text-muted",
              status === "done" && "border-teal/60 text-ink",
              status === "active" && "node-active border-signal text-ink",
              status === "paused" && "border-competitive text-ink",
            )}
          >
            {status === "done" && <Check size={11} className="text-teal" aria-hidden />}
            {st.label}
            <span className="sr-only">: {status}</span>
          </li>
        );
      })}
    </ol>
  );
}
