import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { GitFork, Navigation, RefreshCw } from "lucide-react";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { MuleNetworkGraph } from "../components/MuleNetworkGraph";
import { RiskBadge } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest } from "../services/api";
import type { GraphEdge, GraphNode, MuleCluster } from "../types";

interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
  clusters: MuleCluster[];
}

interface AccountInspection {
  account: {
    id: string;
    holder_name: string;
    upi_id: string;
    account_type: string;
    home_location: string;
    status: string;
    risk_score: number;
    risk_level: string;
  };
  activity_summary: {
    total_incoming_amount: number;
    total_outgoing_amount: number;
    incoming_count: number;
    outgoing_count: number;
    connected_accounts_count: number;
    suspicious_transaction_count: number;
    degree_centrality: number;
    betweenness_centrality: number;
    cluster_id: string | null;
    rapid_forward_count: number;
    cycle_count: number;
  };
  related_alerts: {
    id: string;
    module: string;
    title: string;
    severity: string;
    risk_score: number;
    status: string;
  }[];
  transaction_history: {
    id: string;
    direction: "IN" | "OUT";
    counterparty: string;
    amount: number;
    timestamp: string;
    risk_score: number;
    risk_level: string;
    is_flagged: boolean;
  }[];
}

interface FlowTrace {
  account_id: string;
  upstream_paths: { path: string[]; hops: number; first_hop_amount: number }[];
  downstream_paths: { path: string[]; hops: number; last_hop_amount: number }[];
  highlighted_nodes: string[];
  highlighted_edges: string[];
}

export const MoneyMulePage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const { refreshTick } = useDemo();

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [minRisk, setMinRisk] = useState<number>(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedClusterId, setSelectedClusterId] = useState<string | null>(
    searchParams.get("cluster")
  );
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null);
  const [accountDetail, setAccountDetail] = useState<AccountInspection | null>(null);
  const [trace, setTrace] = useState<FlowTrace | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<GraphResponse>(`/api/mule/graph?min_risk=${minRisk}`);
      setGraph(res);
      if (!selectedAccountId && res.clusters.length > 0) {
        const firstAcc = res.clusters[0].account_ids[0];
        if (firstAcc) {
          setSelectedAccountId(firstAcc);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load network graph");
    } finally {
      setLoading(false);
    }
  }, [minRisk, selectedAccountId]);

  useEffect(() => {
    loadGraph();
  }, [loadGraph, refreshTick]);

  useEffect(() => {
    if (!selectedAccountId) {
      setAccountDetail(null);
      return;
    }
    apiRequest<AccountInspection>(`/api/mule/accounts/${selectedAccountId}`)
      .then((res) => setAccountDetail(res))
      .catch(() => setAccountDetail(null));
  }, [selectedAccountId]);

  const handleTraceFlow = async (accountId: string) => {
    try {
      const res = await apiRequest<FlowTrace>(`/api/mule/accounts/${accountId}/trace?max_depth=3`);
      setTrace(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to trace flow");
    }
  };

  const handleRunAnalysis = async () => {
    setAnalyzing(true);
    try {
      await apiRequest("/api/mule/analyze", { method: "POST" });
      setTrace(null);
      await loadGraph();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Network analysis failed");
    } finally {
      setAnalyzing(false);
    }
  };

  const activeCluster =
    graph?.clusters.find((c) => c.id === selectedClusterId) || graph?.clusters[0] || null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <GitFork className="w-5 h-5 text-amber-400" />
            Module 2: AI-Based Money Mule Network Detection
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            NetworkX directed graph analysis (degree/betweenness centrality, modularity communities,
            rapid pass-through hops, and cycles)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Filter graph by risk"
            value={minRisk}
            onChange={(e) => {
              setMinRisk(Number(e.target.value));
              setTrace(null);
            }}
            className="bg-[#172235] border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200"
          >
            <option value={0}>All Connected Accounts</option>
            <option value={30}>Medium Risk+ &amp; Clusters</option>
            <option value={55}>High / Critical Risk Only</option>
          </select>

          <button
            type="button"
            disabled={analyzing}
            onClick={handleRunAnalysis}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] text-xs font-semibold"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${analyzing ? "animate-spin" : ""}`} />
            {analyzing ? "Running NetworkX..." : "Re-Run Graph Analysis"}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {/* Main Graph + Account Inspector Split */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-8 space-y-4">
          {loading && !graph ? (
            <div className="h-[540px] panel-surface animate-pulse flex items-center justify-center text-xs text-slate-400">
              Building NetworkX graph...
            </div>
          ) : graph && graph.nodes.length === 0 ? (
            <div className="h-[420px] panel-surface flex items-center justify-center text-xs text-slate-400">
              No account nodes match the selected risk threshold.
            </div>
          ) : graph ? (
            <MuleNetworkGraph
              nodes={graph.nodes}
              edges={graph.edges}
              selectedAccountId={selectedAccountId}
              highlightedNodes={trace ? trace.highlighted_nodes : []}
              highlightedEdges={trace ? trace.highlighted_edges : []}
              selectedClusterId={selectedClusterId}
              onSelectAccount={(accId) => {
                setSelectedAccountId(accId);
                setTrace(null);
              }}
            />
          ) : null}

          {trace && (
            <div className="panel-surface p-4 space-y-3 border-[#38BDF8]/40">
              <div className="flex items-center justify-between">
                <div className="text-xs font-semibold text-[#38BDF8]">
                  Money Flow Path Trace for {trace.account_id} ({trace.highlighted_nodes.length}{" "}
                  connected nodes highlighted)
                </div>
                <button
                  type="button"
                  onClick={() => setTrace(null)}
                  className="text-xs text-slate-400 hover:text-white"
                >
                  Clear Trace
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="panel-subtle p-3 space-y-1.5">
                  <div className="font-semibold text-slate-200">Upstream Funding Sources</div>
                  {trace.upstream_paths.length === 0 ? (
                    <div className="text-slate-500">No upstream paths found.</div>
                  ) : (
                    trace.upstream_paths.slice(0, 6).map((p, i) => (
                      <div key={i} className="font-mono text-[11px] text-slate-300">
                        {p.path.join(" → ")}{" "}
                        <span className="text-sky-400">
                          (INR {p.first_hop_amount.toLocaleString()})
                        </span>
                      </div>
                    ))
                  )}
                </div>
                <div className="panel-subtle p-3 space-y-1.5">
                  <div className="font-semibold text-slate-200">Downstream Distribution Paths</div>
                  {trace.downstream_paths.length === 0 ? (
                    <div className="text-slate-500">No downstream paths found.</div>
                  ) : (
                    trace.downstream_paths.slice(0, 6).map((p, i) => (
                      <div key={i} className="font-mono text-[11px] text-slate-300">
                        {p.path.join(" → ")}{" "}
                        <span className="text-amber-400">
                          (INR {p.last_hop_amount.toLocaleString()})
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Right Panel: Selected Account Details */}
        <div className="xl:col-span-4 space-y-4">
          <div className="panel-surface p-5 space-y-4">
            {!accountDetail ? (
              <div className="text-xs text-slate-400 py-8 text-center">
                Click any node in the graph to inspect account centrality, volume, and money flow
                paths.
              </div>
            ) : (
              <>
                <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-3">
                  <div>
                    <div className="font-mono text-sm font-bold text-[#38BDF8]">
                      {accountDetail.account.id}
                    </div>
                    <div className="text-sm font-semibold text-white">
                      {accountDetail.account.holder_name}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {accountDetail.account.upi_id} • {accountDetail.account.account_type} •{" "}
                      {accountDetail.account.home_location}
                    </div>
                  </div>
                  <RiskBadge
                    level={accountDetail.account.risk_level}
                    score={accountDetail.account.risk_score}
                  />
                </div>

                <div className="grid grid-cols-2 gap-2.5 text-xs">
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Total Incoming</div>
                    <div className="font-mono font-bold text-emerald-400 mt-0.5">
                      INR {accountDetail.activity_summary.total_incoming_amount.toLocaleString()}
                    </div>
                  </div>
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Total Outgoing</div>
                    <div className="font-mono font-bold text-amber-400 mt-0.5">
                      INR {accountDetail.activity_summary.total_outgoing_amount.toLocaleString()}
                    </div>
                  </div>
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Connected Accounts</div>
                    <div className="font-mono font-bold text-white mt-0.5">
                      {accountDetail.activity_summary.connected_accounts_count}
                    </div>
                  </div>
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Suspicious Txns</div>
                    <div className="font-mono font-bold text-red-400 mt-0.5">
                      {accountDetail.activity_summary.suspicious_transaction_count}
                    </div>
                  </div>
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Betweenness Centrality</div>
                    <div className="font-mono font-bold text-violet-300 mt-0.5">
                      {accountDetail.activity_summary.betweenness_centrality}
                    </div>
                  </div>
                  <div className="panel-subtle p-2.5">
                    <div className="text-[11px] text-slate-400">Rapid Hops / Cycles</div>
                    <div className="font-mono font-bold text-orange-300 mt-0.5">
                      {accountDetail.activity_summary.rapid_forward_count} /{" "}
                      {accountDetail.activity_summary.cycle_count}
                    </div>
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => handleTraceFlow(accountDetail.account.id)}
                  className="w-full py-2 rounded-lg bg-[#38BDF8]/15 hover:bg-[#38BDF8]/25 border border-[#38BDF8]/40 text-xs font-semibold text-[#38BDF8] flex items-center justify-center gap-2 transition-colors"
                >
                  <Navigation className="w-3.5 h-3.5" />
                  Trace Incoming &amp; Outgoing Flow Paths
                </button>

                <div className="space-y-2">
                  <div className="text-xs font-semibold text-slate-200">
                    Recent Account Transfers
                  </div>
                  <div className="max-h-56 overflow-y-auto space-y-1.5 pr-1">
                    {accountDetail.transaction_history.map((t) => (
                      <div
                        key={t.id}
                        className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[#101827] border border-slate-800 text-[11px]"
                      >
                        <span
                          className={
                            t.direction === "IN"
                              ? "text-emerald-400 font-mono"
                              : "text-amber-400 font-mono"
                          }
                        >
                          {t.direction} {t.counterparty}
                        </span>
                        <span className="font-mono text-white">
                          INR {t.amount.toLocaleString()}
                        </span>
                        <RiskBadge level={t.risk_level} />
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Suspicious Clusters & Explainability */}
      {graph && graph.clusters.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 panel-surface p-5 space-y-3">
            <h2 className="text-sm font-semibold text-white">
              Detected Suspicious Account Clusters
            </h2>
            <div className="space-y-2.5">
              {graph.clusters.map((clu) => (
                <button
                  key={clu.id}
                  type="button"
                  onClick={() => {
                    setSelectedClusterId(clu.id);
                    if (clu.account_ids[0]) setSelectedAccountId(clu.account_ids[0]);
                  }}
                  className={`w-full text-left p-3.5 rounded-lg border transition-colors ${
                    activeCluster?.id === clu.id
                      ? "bg-[#38BDF8]/10 border-[#38BDF8]/40"
                      : "bg-[#101827] border-slate-800 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs text-amber-300">{clu.id}</span>
                    <RiskBadge level={clu.risk_level} score={clu.network_risk_score} />
                  </div>
                  <div className="text-xs font-semibold text-white mt-1">{clu.cluster_name}</div>
                  <div className="text-[11px] text-slate-400 mt-1">
                    Members: {clu.account_ids.join(", ")}
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-7">
            {activeCluster && (
              <ExplanationPanel
                explanation={activeCluster.explanation}
                title={`Cluster ${activeCluster.id} Network Risk Explanation`}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
};
