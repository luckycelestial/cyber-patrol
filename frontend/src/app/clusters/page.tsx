"use client";

<<<<<<< HEAD
import { useEffect, useState } from "react";
import { fetchClusters, type ClustersResponse } from "@/lib/api";
import { VerifyBadge } from "@/components/VerifyBadge";

export default function ClustersPage() {
  const [data, setData] = useState<ClustersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchClusters();
        if (active) setData(res);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load clusters.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="p-8 max-w-6xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold mb-1">Evidence Relationship Clusters</h1>
        <p className="text-slate-400 text-sm">
          Links complaints only when they share exact concrete indicators (UPI ID, phone, email, crypto
          address, domain, or URL). Does not link complaints by shared hosting or IP address alone.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-800 bg-red-950/50 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Nodes (Complaints)</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_nodes ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Shared-Indicator Edges</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_edges ?? 0}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
          <div className="text-xs text-slate-400">Connected Clusters</div>
          <div className="text-3xl font-bold mt-1">{loading ? "—" : data?.summary.total_clusters ?? 0}</div>
        </div>
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Detected Clusters</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading clusters...</p>
        ) : !data || data.clusters.length === 0 ? (
          <p className="text-sm text-slate-400">
            No multi-complaint clusters found yet. Submit two or more complaints sharing an exact
            indicator to view relationships.
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.clusters.map((cluster) => (
              <div key={cluster.cluster_id} className="rounded border border-slate-800 bg-slate-950 p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sm font-semibold">{cluster.cluster_id}</span>
                  <span className="text-xs text-slate-400">{cluster.size} complaints</span>
                </div>
                <div className="text-xs text-slate-300">
                  Members: {cluster.member_ids.join(", ")}
                </div>
                <div className="text-xs text-blue-300 break-all">
                  Shared: {cluster.shared_indicators.join(", ")}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
        <h2 className="text-lg font-semibold">Relationship Edges</h2>
        {loading ? (
          <p className="text-sm text-slate-400">Loading edges...</p>
        ) : !data || data.edges.length === 0 ? (
          <p className="text-sm text-slate-400">No relationship edges recorded.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400 uppercase">
                <tr>
                  <th className="py-2 pr-4">Source</th>
                  <th className="py-2 pr-4">Target</th>
                  <th className="py-2 pr-4">Weight</th>
                  <th className="py-2 pr-4">Evidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {data.edges.map((edge) => (
                  <tr key={`${edge.source}-${edge.target}`}>
                    <td className="py-2 pr-4 font-mono">{edge.source}</td>
                    <td className="py-2 pr-4 font-mono">{edge.target}</td>
                    <td className="py-2 pr-4">{edge.weight}</td>
                    <td className="py-2 pr-4 text-slate-300 break-all">{edge.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {data && data.nodes.length > 0 && (
        <section className="rounded-lg border border-slate-800 bg-slate-900 p-5 space-y-3">
          <h2 className="text-lg font-semibold">All Complaint Nodes</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400 uppercase">
                <tr>
                  <th className="py-2 pr-4">ID</th>
                  <th className="py-2 pr-4">Fraud Type</th>
                  <th className="py-2 pr-4">Indicators</th>
                  <th className="py-2 pr-4">Risk</th>
                  <th className="py-2 pr-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {data.nodes.map((node) => (
                  <tr key={node.id}>
                    <td className="py-2 pr-4 font-mono">{node.id}</td>
                    <td className="py-2 pr-4">{node.fraud_type}</td>
                    <td className="py-2 pr-4">{node.indicator_count}</td>
                    <td className="py-2 pr-4">{node.overall_risk.toFixed(1)}%</td>
                    <td className="py-2 pr-4">
                      <VerifyBadge status={node.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
=======
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import {
  Database,
  Globe,
  Maximize2,
  Network,
  RotateCcw,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { fetchClusters } from "@/lib/api";
import { useTraceGrid } from "@/lib/store";
import { parseExtendedIndicators } from "@/lib/demoData";
import { CopyButton } from "@/components/CopyButton";

type NodeType = "complaint" | "domain" | "upi_id" | "phone" | "telegram";

interface NetNode extends SimulationNodeDatum {
  id: string;
  label: string;
  shortLabel: string;
  type: NodeType;
  complaintCount: number;
  connectedIds: string[];
  isSharedHub: boolean;
  radius: number;
  clusterIdx: number;
  meta: string;
  x: number;
  y: number;
}

interface NetEdge extends SimulationLinkDatum<NetNode> {
  id: string;
  sourceId: string;
  targetId: string;
  label: string;
  isShared: boolean;
}

const NODE_COLOR: Record<NodeType, { fill: string; stroke: string; label: string; singular: string }> = {
  complaint: { fill: "#142B49", stroke: "#0F2038", label: "Complaints", singular: "Complaint" },
  domain: { fill: "#2563EB", stroke: "#1D4ED8", label: "Domains", singular: "Domain" },
  upi_id: { fill: "#B45309", stroke: "#92400E", label: "Payment IDs", singular: "Payment ID" },
  phone: { fill: "#15803D", stroke: "#166534", label: "Phones", singular: "Phone" },
  telegram: { fill: "#6D5CAE", stroke: "#53438E", label: "Social", singular: "Social Handle" },
};

const TYPE_LIST: NodeType[] = ["complaint", "domain", "upi_id", "phone", "telegram"];

function makeShortLabel(type: NodeType, full: string): string {
  if (type === "complaint") {
    const parts = full.split(/[-_]/);
    const tail = parts[parts.length - 1];
    return tail && tail.length <= 5 ? `#${tail}` : full.slice(-6);
  }
  if (type === "domain") {
    const first = full.split(".")[0];
    return first.length > 16 ? `${first.slice(0, 14)}…` : first;
  }
  if (type === "upi_id") {
    const user = full.split("@")[0];
    return user.length > 14 ? `${user.slice(0, 12)}…` : user;
  }
  if (type === "phone") {
    const digits = full.replace(/\D/g, "");
    return `···${digits.slice(-4)}`;
  }
  return full.length > 13 ? `${full.slice(0, 11)}…` : full;
}

/** Crisp inline SVG glyph rendered inside each circular node. */
function NodeGlyph({ type, size }: { type: NodeType; size: number }) {
  const s = size * 0.48;
  switch (type) {
    case "complaint":
      return (
        <g stroke="#FFFFFF" strokeWidth="1.7" fill="none" strokeLinecap="round" strokeLinejoin="round">
          <rect x={-s * 0.72} y={-s * 0.85} width={s * 1.44} height={s * 1.7} rx={2} />
          <line x1={-s * 0.35} y1={-s * 0.3} x2={s * 0.35} y2={-s * 0.3} />
          <line x1={-s * 0.35} y1={s * 0.15} x2={s * 0.35} y2={s * 0.15} />
        </g>
      );
    case "domain":
      return (
        <g stroke="#FFFFFF" strokeWidth="1.6" fill="none">
          <circle r={s * 0.82} />
          <ellipse rx={s * 0.38} ry={s * 0.82} />
          <line x1={-s * 0.82} y1={0} x2={s * 0.82} y2={0} />
        </g>
      );
    case "upi_id":
      return (
        <g fill="#FFFFFF" fontSize={s * 1.45} fontWeight="700" fontFamily="Inter, sans-serif">
          <text textAnchor="middle" dominantBaseline="central" y={0.5}>
            ₹
          </text>
        </g>
      );
    case "phone":
      return (
        <path
          d={`M ${-s * 0.45} ${-s * 0.7} L ${-s * 0.12} ${-s * 0.7} L ${s * 0.05} ${-s * 0.28} L ${-s * 0.18} ${-s * 0.12} C ${-s * 0.05} ${s * 0.16} ${s * 0.1} ${s * 0.3} ${s * 0.32} ${s * 0.42} L ${s * 0.48} ${s * 0.18} L ${s * 0.78} ${s * 0.34} L ${s * 0.78} ${s * 0.68} C ${s * 0.78} ${s * 0.78} ${s * 0.65} ${s * 0.85} ${s * 0.5} ${s * 0.82} C ${-s * 0.15} ${s * 0.72} ${-s * 0.72} ${s * 0.12} ${-s * 0.72} ${-s * 0.5} C ${-s * 0.72} ${-s * 0.62} ${-s * 0.58} ${-s * 0.7} ${-s * 0.45} ${-s * 0.7} Z`}
          fill="#FFFFFF"
        />
      );
    case "telegram":
      return (
        <path
          d={`M ${s * 0.8} ${-s * 0.65} L ${-s * 0.85} ${-s * 0.05} L ${-s * 0.2} ${s * 0.2} L ${s * 0.55} ${-s * 0.4} L ${-s * 0.02} ${s * 0.35} L ${s * 0.42} ${s * 0.72} Z`}
          fill="#FFFFFF"
        />
      );
  }
}

/**
 * Deterministic union-find clustering + radial force-directed simulation.
 * Positions each connected component in a balanced ring first, then settles
 * via d3-force with collision avoidance so clusters stay crisp and readable.
 */
function runForceLayout(
  rawNodes: Omit<NetNode, "x" | "y" | "clusterIdx" | "isSharedHub" | "radius">[],
  rawEdges: Omit<NetEdge, "source" | "target" | "isShared">[]
): { nodes: NetNode[]; edges: NetEdge[] } {
  if (rawNodes.length === 0) return { nodes: [], edges: [] };

  // 1. Union-Find to discover real connected components
  const parent = new Map<string, string>();
  rawNodes.forEach((n) => parent.set(n.id, n.id));
  const find = (x: string): string => {
    let cur = x;
    while (parent.get(cur) !== cur) {
      const p = parent.get(cur)!;
      parent.set(cur, parent.get(p)!);
      cur = p;
    }
    return cur;
  };
  const union = (a: string, b: string) => {
    const ra = find(a);
    const rb = find(b);
    if (ra !== rb) parent.set(ra, rb);
  };
  rawEdges.forEach((e) => {
    if (parent.has(e.sourceId) && parent.has(e.targetId)) union(e.sourceId, e.targetId);
  });

  const compMap = new Map<string, string[]>();
  rawNodes.forEach((n) => {
    const root = find(n.id);
    const list = compMap.get(root) || [];
    list.push(n.id);
    compMap.set(root, list);
  });

  // Sort multi-node clusters largest first; standalone clusters last
  const sortedComps = Array.from(compMap.values()).sort((a, b) => b.length - a.length);
  const nodeClusterIdx = new Map<string, number>();
  const clusterCenters: { x: number; y: number }[] = [];

  const multiComps = sortedComps.filter((c) => c.length > 2);
  const ringCount = Math.max(1, multiComps.length);
  const ringRadius = multiComps.length <= 1 ? 0 : multiComps.length <= 3 ? 210 : 285;

  sortedComps.forEach((ids, idx) => {
    ids.forEach((id) => nodeClusterIdx.set(id, idx));
    if (ids.length > 2) {
      const angle = (2 * Math.PI * idx) / ringCount - Math.PI / 2;
      clusterCenters.push({
        x: Math.cos(angle) * ringRadius * 1.18,
        y: Math.sin(angle) * ringRadius * 0.92,
      });
    } else {
      // Gently place tiny standalone cases on outer perimeter
      const subIdx = idx - multiComps.length;
      const side = subIdx % 2 === 0 ? -1 : 1;
      clusterCenters.push({
        x: side * (ringRadius * 1.35 + 90),
        y: (Math.floor(subIdx / 2) - 0.5) * 140,
      });
    }
  });

  // 2. Initialize nodes with clear visual hierarchy sizing
  const nodes: NetNode[] = rawNodes.map((n, i) => {
    const cIdx = nodeClusterIdx.get(n.id) ?? 0;
    const center = clusterCenters[cIdx] || { x: 0, y: 0 };
    const isSharedHub = n.type !== "complaint" && n.complaintCount >= 2;
    const radius = isSharedHub
      ? Math.min(28, 21 + n.complaintCount * 2)
      : n.type === "complaint"
      ? 16
      : 12.5;
    const angle = (i * 2.39996) % (Math.PI * 2); // golden-angle jitter prevents stacking
    return {
      ...n,
      isSharedHub,
      radius,
      clusterIdx: cIdx,
      x: center.x + Math.cos(angle) * (isSharedHub ? 14 : 65),
      y: center.y + Math.sin(angle) * (isSharedHub ? 14 : 65),
    };
  });

  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const edges: NetEdge[] = rawEdges.map((e) => {
    const tgt = nodeById.get(e.targetId);
    return {
      ...e,
      source: e.sourceId,
      target: e.targetId,
      isShared: Boolean(tgt?.isSharedHub),
    };
  });

  // 3. Deterministic radial force-directed simulation with collision avoidance
  const sim = forceSimulation<NetNode>(nodes)
    .force(
      "link",
      forceLink<NetNode, NetEdge>(edges)
        .id((d) => d.id)
        .distance((d) => (d.isShared ? 68 : 88))
        .strength((d) => (d.isShared ? 0.92 : 0.65))
    )
    .force(
      "charge",
      forceManyBody<NetNode>().strength((d) => (d.isSharedHub ? -380 : d.type === "complaint" ? -260 : -150))
    )
    .force(
      "collide",
      forceCollide<NetNode>()
        .radius((d) => d.radius + 26)
        .iterations(3)
    )
    .force(
      "clusterX",
      forceX<NetNode>((d) => clusterCenters[d.clusterIdx]?.x ?? 0).strength(0.24)
    )
    .force(
      "clusterY",
      forceY<NetNode>((d) => clusterCenters[d.clusterIdx]?.y ?? 0).strength(0.24)
    )
    .stop();

  for (let i = 0; i < 260; i++) {
    sim.tick();
  }

  return { nodes, edges };
}

export default function ClustersPage() {
  const { complaints, demoModeActive, loadDemoDataset, loadingDemo } = useTraceGrid();

  const [apiCount, setApiCount] = useState<number>(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [visibleTypes, setVisibleTypes] = useState<Record<NodeType, boolean>>({
    complaint: true,
    domain: true,
    upi_id: true,
    phone: true,
    telegram: true,
  });

  // Interactive positions override for smooth single-node dragging
  const [posOverrides, setPosOverrides] = useState<Record<string, { x: number; y: number }>>({});
  const [layoutSeed, setLayoutSeed] = useState(0);

  // Pan & Zoom state
  const svgRef = useRef<SVGSVGElement>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragState = useRef<{
    mode: "none" | "pan" | "node";
    nodeId?: string;
    moved: boolean;
    startClientX: number;
    startClientY: number;
    origPanX: number;
    origPanY: number;
    origNodeX: number;
    origNodeY: number;
  }>({
    mode: "none",
    moved: false,
    startClientX: 0,
    startClientY: 0,
    origPanX: 0,
    origPanY: 0,
    origNodeX: 0,
    origNodeY: 0,
  });

  useEffect(() => {
    fetchClusters()
      .then((r) => setApiCount(r.nodes.length))
      .catch(() => setApiCount(0));
  }, []);

  // Build actual nodes & edges dynamically from session complaints (no hardcoding!)
  const { nodes: baseNodes, edges } = useMemo(() => {
    const nodeMap = new Map<
      string,
      Omit<NetNode, "x" | "y" | "clusterIdx" | "isSharedHub" | "radius">
    >();
    const edgeList: Omit<NetEdge, "source" | "target" | "isShared">[] = [];
    const edgeSet = new Set<string>();
    const complaintSets = new Map<string, Set<string>>();

    const ensure = (id: string, label: string, type: NodeType, meta: string) => {
      if (!nodeMap.has(id)) {
        nodeMap.set(id, {
          id,
          label,
          shortLabel: makeShortLabel(type, label),
          type,
          complaintCount: 0,
          connectedIds: [],
          meta,
        });
        complaintSets.set(id, new Set());
      }
      return nodeMap.get(id)!;
    };

    const connect = (cNodeId: string, cid: string, targetId: string, label: string) => {
      const key = `${cNodeId}->${targetId}`;
      if (edgeSet.has(key)) return;
      edgeSet.add(key);
      edgeList.push({ id: key, sourceId: cNodeId, targetId, label });

      const sn = nodeMap.get(cNodeId)!;
      const tn = nodeMap.get(targetId)!;
      if (!sn.connectedIds.includes(targetId)) sn.connectedIds.push(targetId);
      if (!tn.connectedIds.includes(cNodeId)) tn.connectedIds.push(cNodeId);

      const cs = complaintSets.get(targetId)!;
      cs.add(cid);
      tn.complaintCount = cs.size;
    };

    for (const item of complaints) {
      const cid = item.complaint.id;
      const cNodeId = `cmp:${cid}`;
      const cNode = ensure(
        cNodeId,
        cid,
        "complaint",
        item.classification.fraud_type.replaceAll("_", " ")
      );
      complaintSets.get(cNodeId)!.add(cid);
      cNode.complaintCount = 1;

      for (const ind of item.indicators) {
        if (ind.type === "url") {
          try {
            const dom = new URL(ind.value).hostname.toLowerCase();
            const dId = `dom:${dom}`;
            ensure(dId, dom, "domain", ind.value);
            connect(cNodeId, cid, dId, "References domain");
          } catch {
            // ignore invalid URL
          }
        } else if (ind.type === "domain") {
          const dom = ind.value.toLowerCase();
          const dId = `dom:${dom}`;
          ensure(dId, dom, "domain", "Domain indicator");
          connect(cNodeId, cid, dId, "References domain");
        } else if (ind.type === "upi_id") {
          const upi = ind.value.toLowerCase();
          const uId = `upi:${upi}`;
          ensure(uId, upi, "upi_id", "Reported UPI identifier");
          connect(cNodeId, cid, uId, "Shared payment ID");
        } else if (ind.type === "phone") {
          const ph = ind.value.replace(/\s+/g, "");
          const pId = `ph:${ph}`;
          ensure(pId, ph, "phone", "Reported phone number");
          connect(cNodeId, cid, pId, "Reported phone");
        }
      }

      const ext = parseExtendedIndicators(item.complaint.narrative);
      for (const tg of ext.telegram) {
        const tId = `tg:${tg.toLowerCase()}`;
        ensure(tId, tg, "telegram", "Telegram handle");
        connect(cNodeId, cid, tId, "Social handle");
      }
    }

    // Re-order slightly only when user clicks reset layout
    void layoutSeed;
    return runForceLayout(Array.from(nodeMap.values()), edgeList);
  }, [complaints, layoutSeed]);

  // Apply drag position overrides cleanly
  const nodes = useMemo(
    () =>
      baseNodes.map((n) => {
        const ov = posOverrides[n.id];
        return ov ? { ...n, x: ov.x, y: ov.y } : n;
      }),
    [baseNodes, posOverrides]
  );

  const nodeById = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const visibleNodes = useMemo(
    () => nodes.filter((n) => visibleTypes[n.type]),
    [nodes, visibleTypes]
  );
  const visibleNodeSet = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes]);
  const visibleEdges = useMemo(
    () => edges.filter((e) => visibleNodeSet.has(e.sourceId) && visibleNodeSet.has(e.targetId)),
    [edges, visibleNodeSet]
  );

  // Compute tight bounding box for initial auto Fit-to-Screen
  const baseViewBox = useMemo(() => {
    if (visibleNodes.length === 0) return { x: -400, y: -280, w: 800, h: 560 };
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const n of visibleNodes) {
      minX = Math.min(minX, n.x - n.radius - 52);
      maxX = Math.max(maxX, n.x + n.radius + 52);
      minY = Math.min(minY, n.y - n.radius - 36);
      maxY = Math.max(maxY, n.y + n.radius + 46);
    }
    const w = Math.max(680, maxX - minX);
    const h = Math.max(460, maxY - minY);
    return { x: minX, y: minY, w, h };
  }, [visibleNodes]);

  const activeId = selectedId || hoveredId;
  const activeNeighborSet = useMemo(() => {
    const s = new Set<string>();
    if (!activeId) return s;
    const node = nodeById.get(activeId);
    if (!node) return s;
    s.add(activeId);
    node.connectedIds.forEach((cid) => s.add(cid));
    return s;
  }, [activeId, nodeById]);

  const selectedNode = selectedId ? nodeById.get(selectedId) || null : null;
  const hoveredNode = hoveredId && hoveredId !== selectedId ? nodeById.get(hoveredId) || null : null;

  const clientToSvgDelta = useCallback(
    (dxPx: number, dyPx: number) => {
      const svg = svgRef.current;
      if (!svg) return { dx: dxPx, dy: dyPx };
      const rect = svg.getBoundingClientRect();
      const scaleX = baseViewBox.w / Math.max(1, rect.width);
      const scaleY = baseViewBox.h / Math.max(1, rect.height);
      const s = Math.max(scaleX, scaleY) / zoom;
      return { dx: dxPx * s, dy: dyPx * s };
    },
    [baseViewBox, zoom]
  );

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const ds = dragState.current;
    if (ds.mode === "none") return;
    const dxPx = e.clientX - ds.startClientX;
    const dyPx = e.clientY - ds.startClientY;
    if (Math.abs(dxPx) > 3 || Math.abs(dyPx) > 3) ds.moved = true;

    if (ds.mode === "pan") {
      const { dx, dy } = clientToSvgDelta(dxPx, dyPx);
      setPan({ x: ds.origPanX + dx * zoom, y: ds.origPanY + dy * zoom });
    } else if (ds.mode === "node" && ds.nodeId) {
      const { dx, dy } = clientToSvgDelta(dxPx, dyPx);
      setPosOverrides((prev) => ({
        ...prev,
        [ds.nodeId!]: { x: ds.origNodeX + dx, y: ds.origNodeY + dy },
      }));
    }
  };

  const handlePointerUp = () => {
    dragState.current.mode = "none";
  };

  const handleResetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelectedId(null);
    setPosOverrides({});
  };

  const handleFitView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  const centerX = baseViewBox.x + baseViewBox.w / 2;
  const centerY = baseViewBox.y + baseViewBox.h / 2;

  // Keep latest view state in refs so our single native non-passive wheel listener
  // never re-attaches or creates duplicate handlers across renders.
  const zoomRef = useRef(zoom);
  const panRef = useRef(pan);
  const viewBoxRef = useRef(baseViewBox);
  useEffect(() => {
    zoomRef.current = zoom;
  }, [zoom]);
  useEffect(() => {
    panRef.current = pan;
  }, [pan]);
  useEffect(() => {
    viewBoxRef.current = baseViewBox;
  }, [baseViewBox]);

  const hasGraph = visibleNodes.length > 0;

  // Scoped non-passive wheel handler: isolates mouse-wheel & trackpad pinch zoom
  // strictly to the graph SVG, anchors zoom around the cursor, and leaves browser
  // zoom/scroll completely untouched outside the graph.
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;

    const MIN_ZOOM = 0.45;
    const MAX_ZOOM = 3.2;

    const onWheel = (e: WheelEvent) => {
      // Cancel default scrolling and browser pinch-zoom ONLY inside the graph SVG
      e.preventDefault();
      e.stopPropagation();

      // Trackpad pinch emits wheel events with ctrlKey=true and small deltaY values
      const sensitivity = e.ctrlKey ? 0.01 : 0.0018;
      const scaleFactor = Math.exp(-e.deltaY * sensitivity);

      const oldZoom = zoomRef.current;
      const newZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, oldZoom * scaleFactor));
      if (Math.abs(newZoom - oldZoom) < 0.0001) return;

      // Convert cursor position into current SVG viewBox coordinates so zoom anchors at cursor
      const rect = svg.getBoundingClientRect();
      const vb = viewBoxRef.current;
      const scaleX = rect.width / Math.max(1, vb.w);
      const scaleY = rect.height / Math.max(1, vb.h);
      const meetScale = Math.min(scaleX, scaleY);
      const renderedW = vb.w * meetScale;
      const renderedH = vb.h * meetScale;
      const offsetX = (rect.width - renderedW) / 2;
      const offsetY = (rect.height - renderedH) / 2;

      const cursorVbX = vb.x + (e.clientX - rect.left - offsetX) / Math.max(0.0001, meetScale);
      const cursorVbY = vb.y + (e.clientY - rect.top - offsetY) / Math.max(0.0001, meetScale);

      const cx = vb.x + vb.w / 2;
      const cy = vb.y + vb.h / 2;
      const oldPan = panRef.current;

      // World point currently under the cursor
      const worldX = (cursorVbX - cx - oldPan.x) / oldZoom + cx;
      const worldY = (cursorVbY - cy - oldPan.y) / oldZoom + cy;

      // Adjust pan so the exact same world point remains under the cursor after scaling
      const nextPanX = cursorVbX - cx - (worldX - cx) * newZoom;
      const nextPanY = cursorVbY - cy - (worldY - cy) * newZoom;

      zoomRef.current = newZoom;
      panRef.current = { x: nextPanX, y: nextPanY };
      setZoom(newZoom);
      setPan({ x: nextPanX, y: nextPanY });
    };

    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      svg.removeEventListener("wheel", onWheel);
    };
  }, [hasGraph]);

  return (
    <div className="flex flex-col gap-3" style={{ height: "calc(100vh - 138px)", minHeight: 560 }}>
      {/* Slim Minimal Header + Dot Legend + Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold tracking-tight text-ink">Intelligence Graph</h1>
          {demoModeActive && (
            <span className="rounded-md border border-hairline bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-ink-secondary">
              Demo Dataset
            </span>
          )}
          <div className="hidden items-center gap-1 border-l border-hairline pl-3 sm:flex">
            {TYPE_LIST.map((type) => {
              const active = visibleTypes[type];
              return (
                <button
                  key={type}
                  type="button"
                  onClick={() => setVisibleTypes((prev) => ({ ...prev, [type]: !prev[type] }))}
                  aria-pressed={active}
                  className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs transition-opacity ${
                    active ? "text-ink hover:bg-slate-200/60" : "text-ink-muted line-through opacity-50"
                  }`}
                >
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: NODE_COLOR[type].fill }}
                    aria-hidden="true"
                  />
                  <span>{NODE_COLOR[type].label}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex items-center rounded-lg border border-hairline bg-surface p-0.5 shadow-card">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(0.45, Number((z - 0.18).toFixed(2))))}
              className="rounded-md p-1.5 text-ink-secondary hover:bg-canvas hover:text-ink"
              aria-label="Zoom out"
              title="Zoom out"
            >
              <ZoomOut className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(3.2, Number((z + 0.18).toFixed(2))))}
              className="rounded-md p-1.5 text-ink-secondary hover:bg-canvas hover:text-ink"
              aria-label="Zoom in"
              title="Zoom in"
            >
              <ZoomIn className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={handleFitView}
              className="ml-0.5 rounded-md border-l border-hairline p-1.5 text-ink-secondary hover:bg-canvas hover:text-ink"
              aria-label="Fit network to screen"
              title="Fit to screen"
            >
              <Maximize2 className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => {
                handleResetView();
                setLayoutSeed((s) => s + 1);
              }}
              className="rounded-md p-1.5 text-ink-secondary hover:bg-canvas hover:text-ink"
              aria-label="Reset network layout"
              title="Reset layout"
            >
              <RotateCcw className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {/* Full-Viewport Pure Visual Network Canvas */}
      <div className="relative flex-1 overflow-hidden rounded-[14px] border border-hairline bg-white shadow-card">
        {visibleNodes.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center px-6 text-center">
            <Network className="h-10 w-10 text-ink-muted" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-ink">No relationships to display yet</p>
            <p className="mt-1 text-xs text-ink-secondary">
              Backend returned {apiCount} cluster nodes. Upload complaints or load the demo dataset.
            </p>
            <div className="mt-4 flex gap-2.5">
              <Link href="/upload" className="tg-btn-primary text-xs">
                Upload Complaints
              </Link>
              <button
                type="button"
                onClick={() => loadDemoDataset()}
                disabled={loadingDemo}
                className="tg-btn-secondary text-xs"
              >
                <Database className="h-3.5 w-3.5" aria-hidden="true" />
                {loadingDemo ? "Loading..." : "Load Demo Dataset"}
              </button>
            </div>
          </div>
        ) : (
          <>
            <svg
              ref={svgRef}
              viewBox={`${baseViewBox.x} ${baseViewBox.y} ${baseViewBox.w} ${baseViewBox.h}`}
              preserveAspectRatio="xMidYMid meet"
              className="h-full w-full cursor-grab touch-none overscroll-contain active:cursor-grabbing"
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                dragState.current = {
                  mode: "pan",
                  moved: false,
                  startClientX: e.clientX,
                  startClientY: e.clientY,
                  origPanX: pan.x,
                  origPanY: pan.y,
                  origNodeX: 0,
                  origNodeY: 0,
                };
              }}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerLeave={() => {
                handlePointerUp();
                setHoveredId(null);
              }}
              onClick={() => {
                if (!dragState.current.moved) setSelectedId(null);
              }}
              role="img"
              aria-label="Interactive radial force-directed cyber intelligence network graph"
            >
              <defs>
                <pattern
                  id="tg-net-dots"
                  width="26"
                  height="26"
                  patternUnits="userSpaceOnUse"
                >
                  <circle cx="2" cy="2" r="1" fill="#E2E8F0" />
                </pattern>
                <filter id="tg-node-shadow" x="-30%" y="-30%" width="160%" height="160%">
                  <feDropShadow dx="0" dy="2" stdDeviation="2.5" floodColor="#142B49" floodOpacity="0.16" />
                </filter>
                <filter id="tg-hub-glow" x="-40%" y="-40%" width="180%" height="180%">
                  <feDropShadow dx="0" dy="3" stdDeviation="4" floodColor="#142B49" floodOpacity="0.22" />
                </filter>
              </defs>

              {/* Subtle dot grid background */}
              <rect
                x={baseViewBox.x - 1600}
                y={baseViewBox.y - 1600}
                width={baseViewBox.w + 3200}
                height={baseViewBox.h + 3200}
                fill="url(#tg-net-dots)"
              />

              <g
                transform={`translate(${centerX + pan.x}, ${centerY + pan.y}) scale(${zoom}) translate(${-centerX}, ${-centerY})`}
              >
                {/* Smooth Curved Edges */}
                {visibleEdges.map((edge, idx) => {
                  const src = nodeById.get(edge.sourceId);
                  const tgt = nodeById.get(edge.targetId);
                  if (!src || !tgt) return null;

                  const dx = tgt.x - src.x;
                  const dy = tgt.y - src.y;
                  const len = Math.max(1, Math.hypot(dx, dy));
                  const bend = (idx % 2 === 0 ? 1 : -1) * Math.min(22, len * 0.14);
                  const cx = (src.x + tgt.x) / 2 - (dy / len) * bend;
                  const cy = (src.y + tgt.y) / 2 + (dx / len) * bend;
                  const d = `M ${src.x} ${src.y} Q ${cx} ${cy} ${tgt.x} ${tgt.y}`;

                  const isEdgeActive =
                    activeId != null &&
                    (edge.sourceId === activeId || edge.targetId === activeId);

                  const stroke = isEdgeActive
                    ? "#2563EB"
                    : edge.isShared
                    ? "#64748B"
                    : "#CBD5E1";
                  const strokeWidth = isEdgeActive ? 2.8 : edge.isShared ? 2.0 : 1.25;
                  const opacity = activeId
                    ? isEdgeActive
                      ? 1
                      : 0.14
                    : edge.isShared
                    ? 0.68
                    : 0.72;

                  return (
                    <path
                      key={edge.id}
                      d={d}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={strokeWidth}
                      strokeLinecap="round"
                      opacity={opacity}
                      style={{ transition: "opacity 160ms ease" }}
                    />
                  );
                })}

                {/* Nodes: Rendered ordinary first, then complaints, then shared hubs on top */}
                {[...visibleNodes]
                  .sort(
                    (a, b) =>
                      (a.isSharedHub ? 2 : a.type === "complaint" ? 1 : 0) -
                      (b.isSharedHub ? 2 : b.type === "complaint" ? 1 : 0)
                  )
                  .map((node) => {
                    const color = NODE_COLOR[node.type];
                    const isSelected = selectedId === node.id;
                    const isConnected = activeNeighborSet.has(node.id);
                    const opacity = activeId && !isConnected ? 0.25 : 1;

                    return (
                      <g
                        key={node.id}
                        transform={`translate(${node.x}, ${node.y})`}
                        opacity={opacity}
                        style={{ transition: "opacity 160ms ease" }}
                        className="cursor-pointer"
                        onPointerDown={(e) => {
                          e.stopPropagation();
                          dragState.current = {
                            mode: "node",
                            nodeId: node.id,
                            moved: false,
                            startClientX: e.clientX,
                            startClientY: e.clientY,
                            origPanX: 0,
                            origPanY: 0,
                            origNodeX: node.x,
                            origNodeY: node.y,
                          };
                        }}
                        onMouseEnter={() => setHoveredId(node.id)}
                        onMouseLeave={() => setHoveredId((p) => (p === node.id ? null : p))}
                        onClick={(e) => {
                          e.stopPropagation();
                          if (dragState.current.moved) return;
                          setSelectedId((p) => (p === node.id ? null : node.id));
                        }}
                      >
                        <title>{`${color.singular}: ${node.label}`}</title>

                        {/* Highlight outer ring for selected or shared hubs */}
                        {(isSelected || node.isSharedHub) && (
                          <circle
                            r={node.radius + (isSelected ? 6 : 4)}
                            fill={isSelected ? "#2563EB" : color.fill}
                            opacity={isSelected ? 0.22 : 0.14}
                          />
                        )}

                        {/* Main solid circular node */}
                        <circle
                          r={node.radius}
                          fill={color.fill}
                          stroke={isSelected ? "#2563EB" : "#FFFFFF"}
                          strokeWidth={isSelected ? 3 : node.isSharedHub ? 2.5 : 1.8}
                          filter={node.isSharedHub ? "url(#tg-hub-glow)" : "url(#tg-node-shadow)"}
                        />

                        {/* Crisp internal glyph */}
                        <NodeGlyph type={node.type} size={node.radius * 2} />

                        {/* Tiny corner multiplier badge for shared indicator hubs */}
                        {node.isSharedHub && (
                          <g transform={`translate(${node.radius * 0.78}, ${-node.radius * 0.75})`}>
                            <circle r={9.5} fill="#142B49" stroke="#FFFFFF" strokeWidth={1.6} />
                            <text
                              textAnchor="middle"
                              dominantBaseline="central"
                              fontSize="9"
                              fontWeight="700"
                              fill="#FFFFFF"
                              fontFamily="Inter, sans-serif"
                            >
                              {node.complaintCount}
                            </text>
                          </g>
                        )}

                        {/* Compact crisp label pill below node */}
                        <text
                          y={node.radius + 14}
                          textAnchor="middle"
                          fontSize={node.isSharedHub ? "11.5" : "10.5"}
                          fontWeight={node.isSharedHub || isSelected ? "600" : "500"}
                          fontFamily={
                            node.type === "complaint"
                              ? "Inter, sans-serif"
                              : "ui-monospace, SFMono-Regular, monospace"
                          }
                          fill="#172B4D"
                          stroke="#FFFFFF"
                          strokeWidth="3.5"
                          paintOrder="stroke"
                          className="pointer-events-none"
                        >
                          {node.shortLabel}
                        </text>
                      </g>
                    );
                  })}
              </g>
            </svg>

            {/* Lightweight Hover Tooltip (only when hovering unselected node) */}
            {hoveredNode && (
              <div className="pointer-events-none absolute left-4 top-4 max-w-xs rounded-xl border border-hairline bg-surface/95 px-3.5 py-2 shadow-elevated backdrop-blur-sm">
                <div className="flex items-center gap-2 text-[11px] font-medium text-ink-secondary">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: NODE_COLOR[hoveredNode.type].fill }}
                    aria-hidden="true"
                  />
                  <span>{NODE_COLOR[hoveredNode.type].singular}</span>
                  {hoveredNode.isSharedHub && (
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-ink">
                      {hoveredNode.complaintCount} complaints
                    </span>
                  )}
                </div>
                <div className="mt-0.5 font-mono text-xs font-semibold text-ink break-all">
                  {hoveredNode.label}
                </div>
              </div>
            )}

            {/* Compact Floating Popover (ONLY appears when a node is selected) */}
            {selectedNode && (
              <div
                className="absolute right-4 top-4 w-72 rounded-[14px] border border-hairline bg-surface p-4 shadow-elevated"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex items-start justify-between gap-2">
                  <span
                    className="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-medium text-white"
                    style={{ backgroundColor: NODE_COLOR[selectedNode.type].fill }}
                  >
                    {NODE_COLOR[selectedNode.type].singular}
                  </span>
                  <button
                    type="button"
                    onClick={() => setSelectedId(null)}
                    className="rounded p-0.5 text-ink-muted hover:bg-slate-100 hover:text-ink"
                    aria-label="Close details popover"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                <div className="mt-2.5 flex items-start justify-between gap-2">
                  <div className="font-mono text-xs font-semibold text-ink break-all">
                    {selectedNode.label}
                  </div>
                  <CopyButton text={selectedNode.label} label="Copy" />
                </div>

                <div className="mt-2 flex items-center gap-3 text-xs text-ink-secondary">
                  <span>
                    <strong className="text-ink">{selectedNode.complaintCount}</strong> complaint(s)
                  </span>
                  <span>•</span>
                  <span>
                    <strong className="text-ink">{selectedNode.connectedIds.length}</strong> link(s)
                  </span>
                </div>

                {selectedNode.isSharedHub && (
                  <p className="mt-2 text-[11px] text-ink-secondary">
                    Shared across {selectedNode.complaintCount} complaints (potential relationship
                    only).
                  </p>
                )}

                <div className="mt-3 flex gap-2">
                  {selectedNode.type === "domain" && (
                    <Link
                      href={`/investigate?url=${encodeURIComponent(`https://${selectedNode.label}`)}`}
                      className="tg-btn-primary flex-1 py-1.5 text-xs"
                    >
                      <Globe className="h-3.5 w-3.5" aria-hidden="true" />
                      Investigate
                    </Link>
                  )}
                  {selectedNode.type === "complaint" && (
                    <Link href="/upload" className="tg-btn-secondary flex-1 py-1.5 text-xs">
                      Open Complaint
                    </Link>
                  )}
                  {selectedNode.type === "upi_id" && (
                    <Link
                      href="/investigate?tab=payments"
                      className="tg-btn-secondary flex-1 py-1.5 text-xs"
                    >
                      Payment Intel
                    </Link>
                  )}
                </div>
              </div>
            )}

            {/* Ultra-minimal corner hint */}
            <div className="pointer-events-none absolute bottom-3 left-4 text-[11px] text-ink-muted">
              Drag nodes or pan • Scroll to zoom • Shared hubs show complaint count
            </div>
          </>
        )}
      </div>
    </div>
>>>>>>> origin/ui-updates
  );
}
