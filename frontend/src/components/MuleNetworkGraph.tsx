import React, { useEffect, useRef } from "react";
import * as d3 from "d3";
import type { GraphEdge, GraphNode } from "../types";
import { RISK_COLORS } from "./RiskBadge";

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selectedAccountId: string | null;
  highlightedNodes: string[];
  highlightedEdges: string[];
  selectedClusterId: string | null;
  onSelectAccount: (accountId: string) => void;
}

interface SimNode extends d3.SimulationNodeDatum, GraphNode {}
interface SimLink extends d3.SimulationLinkDatum<SimNode> {
  id: string;
  tx_count: number;
  total_amount: number;
  relationship_risk_score: number;
  pattern_tags: string[];
  min_hop_delay_minutes: number | null;
}

export const MuleNetworkGraph: React.FC<Props> = ({
  nodes,
  edges,
  selectedAccountId,
  highlightedNodes,
  highlightedEdges,
  selectedClusterId,
  onSelectAccount,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const zoomBehaviorRef = useRef<d3.ZoomBehavior<SVGSVGElement, unknown> | null>(null);

  useEffect(() => {
    if (!svgRef.current) return;
    const svg = d3.select(svgRef.current);
    svg.selectAll("*").remove();

    const width = svgRef.current.clientWidth || 860;
    const height = svgRef.current.clientHeight || 540;

    const defs = svg.append("defs");
    const addMarker = (id: string, color: string) => {
      defs
        .append("marker")
        .attr("id", id)
        .attr("viewBox", "0 -5 10 10")
        .attr("refX", 21)
        .attr("refY", 0)
        .attr("markerWidth", 6)
        .attr("markerHeight", 6)
        .attr("orient", "auto")
        .append("path")
        .attr("d", "M0,-5L10,0L0,5")
        .attr("fill", color);
    };
    addMarker("arrow-normal", "#475569");
    addMarker("arrow-risk", "#F97316");
    addMarker("arrow-highlight", "#38BDF8");

    const container = svg.append("g");

    const zoom = d3
      .zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.25, 4])
      .on("zoom", (event) => {
        container.attr("transform", event.transform.toString());
      });
    zoomBehaviorRef.current = zoom;
    svg.call(zoom);

    if (nodes.length === 0) return;

    const nodeMap = new Map<string, SimNode>();
    const simNodes: SimNode[] = nodes.map((n) => {
      const sn: SimNode = { ...n };
      nodeMap.set(n.id, sn);
      return sn;
    });

    const simLinks: SimLink[] = edges
      .filter((e) => nodeMap.has(e.source) && nodeMap.has(e.target))
      .map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        tx_count: e.tx_count,
        total_amount: e.total_amount,
        relationship_risk_score: e.relationship_risk_score,
        pattern_tags: e.pattern_tags,
        min_hop_delay_minutes: e.min_hop_delay_minutes,
      }));

    const highlightNodeSet = new Set(highlightedNodes);
    const highlightEdgeSet = new Set(highlightedEdges);
    const hasPathHighlight = highlightNodeSet.size > 0;

    const link = container
      .append("g")
      .selectAll("line")
      .data(simLinks)
      .join("line")
      .attr("stroke", (d) => {
        if (highlightEdgeSet.has(d.id)) return "#38BDF8";
        if (d.relationship_risk_score >= 55 || d.pattern_tags.includes("rapid_hop"))
          return "#F97316";
        return "#334155";
      })
      .attr("stroke-opacity", (d) => {
        if (hasPathHighlight) return highlightEdgeSet.has(d.id) ? 0.95 : 0.14;
        return d.relationship_risk_score >= 45 ? 0.85 : 0.45;
      })
      .attr("stroke-width", (d) => {
        if (highlightEdgeSet.has(d.id)) return 2.8;
        return Math.min(3.5, Math.max(1.1, Math.log10(Math.max(d.total_amount, 100)) - 1.8));
      })
      .attr("marker-end", (d) => {
        if (highlightEdgeSet.has(d.id)) return "url(#arrow-highlight)";
        if (d.relationship_risk_score >= 55 || d.pattern_tags.includes("rapid_hop"))
          return "url(#arrow-risk)";
        return "url(#arrow-normal)";
      });

    const nodeGroup = container
      .append("g")
      .selectAll("g")
      .data(simNodes)
      .join("g")
      .attr("tabindex", "0")
      .attr("role", "button")
      .attr(
        "aria-label",
        (d) =>
          `Inspect account ${d.id}, ${d.holder_name}, risk ${d.risk_score.toFixed(1)} (${d.risk_level})`
      )
      .style("cursor", "pointer")
      .on("click", (_, d) => {
        onSelectAccount(d.id);
      })
      .on("keydown", (event: KeyboardEvent, d) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelectAccount(d.id);
        }
      });

    // Cluster halo ring
    nodeGroup
      .filter((d) => Boolean(d.cluster_id))
      .append("circle")
      .attr("r", (d) => (d.id === selectedAccountId ? 22 : 17))
      .attr("fill", "none")
      .attr("stroke", (d) =>
        selectedClusterId && d.cluster_id === selectedClusterId ? "#38BDF8" : "#8B5CF6"
      )
      .attr("stroke-width", (d) =>
        selectedClusterId && d.cluster_id === selectedClusterId ? 2.2 : 1.2
      )
      .attr("stroke-dasharray", "3 2")
      .attr("opacity", 0.85);

    nodeGroup
      .append("circle")
      .attr("r", (d) => {
        const base = d.visibility === "external_stub" ? 8 : d.risk_score >= 55 ? 11.5 : 8.5;
        return d.id === selectedAccountId ? base + 3 : base;
      })
      .attr("fill", (d) =>
        d.visibility === "external_stub" ? "#64748B" : RISK_COLORS[d.risk_level]?.hex || "#22C55E"
      )
      .attr("fill-opacity", (d) => {
        if (hasPathHighlight && !highlightNodeSet.has(d.id)) return 0.22;
        return d.visibility === "external_stub" ? 0.65 : 0.92;
      })
      .attr("stroke", (d) =>
        d.id === selectedAccountId
          ? "#F8FAFC"
          : d.visibility === "external_stub"
            ? "#CBD5E1"
            : "#0B1220"
      )
      .attr("stroke-dasharray", (d) => (d.visibility === "external_stub" ? "3 2" : null))
      .attr("stroke-width", (d) => (d.id === selectedAccountId ? 2.5 : 1.5));

    nodeGroup
      .append("text")
      .text((d) => d.id)
      .attr("x", 13)
      .attr("y", 4)
      .attr("font-size", "10px")
      .attr("font-family", '"JetBrains Mono", monospace')
      .attr("fill", (d) =>
        d.risk_score >= 55 || d.id === selectedAccountId || highlightNodeSet.has(d.id)
          ? "#F8FAFC"
          : "#94A3B8"
      )
      .attr("opacity", (d) => {
        if (hasPathHighlight) return highlightNodeSet.has(d.id) ? 1 : 0.15;
        return d.risk_score >= 40 || d.cluster_id ? 1 : 0.65;
      });

    nodeGroup
      .append("title")
      .text((d) =>
        d.visibility === "external_stub"
          ? `${d.id} (${d.bank_code || "External"}) — External – limited visibility\nIn: INR ${d.total_in.toLocaleString()} | Out: INR ${d.total_out.toLocaleString()}`
          : `${d.id} (${d.holder_name})\nRisk: ${d.risk_score.toFixed(1)} (${d.risk_level})\nIn: INR ${d.total_in.toLocaleString()} | Out: INR ${d.total_out.toLocaleString()}\nBetweenness: ${d.betweenness_centrality}`
      );

    const drag = d3
      .drag<SVGGElement, SimNode>()
      .on("start", (event, d) => {
        if (!event.active) simulation.alphaTarget(0.25).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on("drag", (event, d) => {
        d.fx = event.x;
        d.fy = event.y;
      })
      .on("end", (event, d) => {
        if (!event.active) simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      });

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    nodeGroup.call(drag as any);

    const simulation = d3
      .forceSimulation<SimNode>(simNodes)
      .force(
        "link",
        d3
          .forceLink<SimNode, SimLink>(simLinks)
          .id((d) => d.id)
          .distance((d) => (d.pattern_tags.includes("rapid_hop") ? 72 : 95))
      )
      .force("charge", d3.forceManyBody().strength(-210))
      .force("center", d3.forceCenter(width / 2, height / 2))
      .force("collision", d3.forceCollide().radius(24))
      .on("tick", () => {
        link
          .attr("x1", (d) => (d.source as SimNode).x ?? 0)
          .attr("y1", (d) => (d.source as SimNode).y ?? 0)
          .attr("x2", (d) => (d.target as SimNode).x ?? 0)
          .attr("y2", (d) => (d.target as SimNode).y ?? 0);

        nodeGroup.attr("transform", (d) => `translate(${d.x ?? 0},${d.y ?? 0})`);
      });

    // Pre-stabilize layout quickly
    for (let i = 0; i < 60; i++) simulation.tick();

    return () => {
      simulation.stop();
    };
  }, [
    nodes,
    edges,
    selectedAccountId,
    highlightedNodes,
    highlightedEdges,
    selectedClusterId,
    onSelectAccount,
  ]);

  const handleZoom = (factor: number) => {
    if (!svgRef.current || !zoomBehaviorRef.current) return;
    d3.select(svgRef.current)
      .transition()
      .duration(250)
      .call(zoomBehaviorRef.current.scaleBy, factor);
  };

  const handleReset = () => {
    if (!svgRef.current || !zoomBehaviorRef.current) return;
    d3.select(svgRef.current)
      .transition()
      .duration(300)
      .call(zoomBehaviorRef.current.transform, d3.zoomIdentity);
  };

  return (
    <div
      className="relative w-full h-[540px] rounded-xl bg-[#0B1220] border border-slate-800 overflow-hidden"
      role="region"
      aria-label="Money mule transaction network visualization"
    >
      <svg
        ref={svgRef}
        className="w-full h-full"
        role="img"
        aria-label={`Interactive money mule network graph showing ${nodes.length} accounts and ${edges.length} transfer corridors`}
      />

      <div className="absolute top-3 left-3 flex flex-wrap items-center gap-3 px-3 py-1.5 rounded-lg bg-[#101827]/90 border border-slate-700/60 text-[11px] text-slate-300">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" /> Low
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> Medium
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-orange-500" /> High
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-red-500" /> Critical
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-3 h-3 rounded-full border border-dashed border-violet-400" /> Mule
          Cluster
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-slate-500 border border-dashed border-slate-300" />{" "}
          External Stub
        </span>
      </div>

      <div className="absolute top-3 right-3 flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => handleZoom(1.25)}
          aria-label="Zoom in network graph"
          className="px-2.5 py-1 rounded bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200"
        >
          +
        </button>
        <button
          type="button"
          onClick={() => handleZoom(0.8)}
          aria-label="Zoom out network graph"
          className="px-2.5 py-1 rounded bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200"
        >
          -
        </button>
        <button
          type="button"
          onClick={handleReset}
          aria-label="Reset network graph zoom and pan"
          className="px-2.5 py-1 rounded bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200"
        >
          Reset View
        </button>
      </div>

      <div className="absolute bottom-3 left-3 text-[11px] text-slate-500 bg-[#101827]/85 px-2.5 py-1 rounded border border-slate-800">
        Scroll to zoom • Drag background to pan • Drag or click any account node to inspect & trace
        flow
      </div>
    </div>
  );
};
