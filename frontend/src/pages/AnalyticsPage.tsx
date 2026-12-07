import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download, Sparkles } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RISK_COLORS } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest, downloadProtectedFile } from "../services/api";
import type { RiskLevel } from "../types";

interface EvalMetrics {
  precision: number;
  precision_ci?: [number, number];
  recall: number;
  recall_ci?: [number, number];
  f1_score: number;
  f1_ci?: [number, number];
  pr_auc?: number;
  pr_auc_ci?: [number, number];
  false_positive_rate: number;
  false_negative_rate: number;
  confusion_matrix: { tp: number; fp: number; tn: number; fn: number };
}

interface AnalyticsResponse {
  kpis: {
    total_transactions_analyzed: number;
    flagged_transactions: number;
    total_alerts: number;
    suspicious_clusters: number;
    ato_alerts: number;
    cross_module_incidents: number;
    total_investigations: number;
    resolved_investigations: number;
    false_positives: number;
    false_positive_rate_pct: number;
  };
  risk_distribution: { level: RiskLevel; count: number }[];
  investigation_statuses: { status: string; count: number }[];
  alert_trends: {
    date: string;
    upi_fraud: number;
    money_mule: number;
    account_takeover: number;
    cross_module: number;
  }[];
  model_evaluation: {
    dataset_note: string;
    split_counts: {
      train_normal_only: number;
      train_fraud_held_out: number;
      validation: number;
      test: number;
    };
    tuned_hybrid_threshold: number;
    isolation_forest_only: EvalMetrics;
    rule_statistical_only: EvalMetrics;
    hybrid_detector: EvalMetrics;
  };
  held_out_evaluation?: {
    available: boolean;
    reason?: string;
    dataset_note?: string;
    split_counts?: { train: number; test: number };
    normal_only_baseline?: EvalMetrics;
    rule_filtered_baseline?: EvalMetrics;
  };
}

export const AnalyticsPage: React.FC = () => {
  const { refreshTick } = useDemo();
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [days, setDays] = useState(30);
  const [moduleFilter, setModuleFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ days: String(days) });
    if (moduleFilter) params.set("module", moduleFilter);
    if (riskFilter) params.set("risk_level", riskFilter);
    try {
      const res = await apiRequest<AnalyticsResponse>(
        `/api/analytics/summary?${params.toString()}`
      );
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setLoading(false);
    }
  }, [days, moduleFilter, riskFilter]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics, refreshTick]);

  const exportCsv = async (dataset: "transactions" | "alerts" | "investigations") => {
    try {
      await downloadProtectedFile(
        `/api/analytics/export-csv?dataset=${dataset}`,
        `finshield_${dataset}.csv`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV export failed");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-[#38BDF8]" />
            Analytics, Model Evaluation &amp; Reports
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Live metrics computed from persisted database records and strictly separated synthetic
            benchmark evaluation
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => exportCsv("transactions")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200"
          >
            <Download className="w-3.5 h-3.5" />
            Export Transactions CSV
          </button>
          <button
            type="button"
            onClick={() => exportCsv("alerts")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200"
          >
            <Download className="w-3.5 h-3.5" />
            Export Alerts CSV
          </button>
          <button
            type="button"
            onClick={() => exportCsv("investigations")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#38BDF8]/15 hover:bg-[#38BDF8]/25 border border-[#38BDF8]/40 text-xs font-semibold text-[#38BDF8]"
          >
            <Download className="w-3.5 h-3.5" />
            Export Investigations CSV
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="panel-surface p-4 flex flex-wrap items-center gap-3 text-xs">
        <select
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
          className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
        >
          <option value={7}>Last 7 Days</option>
          <option value={14}>Last 14 Days</option>
          <option value={30}>Last 30 Days</option>
        </select>

        <select
          value={moduleFilter}
          onChange={(e) => setModuleFilter(e.target.value)}
          className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
        >
          <option value="">All Modules</option>
          <option value="upi_fraud">UPI Fraud</option>
          <option value="money_mule">Mule Network</option>
          <option value="account_takeover">Account Takeover</option>
          <option value="cross_module">Cross-Module</option>
        </select>

        <select
          value={riskFilter}
          onChange={(e) => setRiskFilter(e.target.value)}
          className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
        >
          <option value="">All Risk Levels</option>
          <option value="Critical">Critical</option>
          <option value="High">High</option>
          <option value="Medium">Medium</option>
          <option value="Low">Low</option>
        </select>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {loading && !data ? (
        <div className="panel-surface p-10 text-center text-xs text-slate-400">
          Computing analytics...
        </div>
      ) : data ? (
        <>
          {/* KPIs */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-4">
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Txns Analyzed</div>
              <div className="font-mono text-2xl font-bold text-white mt-1">
                {data.kpis.total_transactions_analyzed}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Flagged Txns</div>
              <div className="font-mono text-2xl font-bold text-orange-400 mt-1">
                {data.kpis.flagged_transactions}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Cross-Module Cases</div>
              <div className="font-mono text-2xl font-bold text-violet-300 mt-1">
                {data.kpis.cross_module_incidents}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Resolved Cases</div>
              <div className="font-mono text-2xl font-bold text-emerald-400 mt-1">
                {data.kpis.resolved_investigations} / {data.kpis.total_investigations}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">False-Positive Rate</div>
              <div className="font-mono text-2xl font-bold text-slate-200 mt-1">
                {data.kpis.false_positive_rate_pct}%
              </div>
            </div>
          </div>

          {/* Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-7 panel-surface p-5">
              <div className="text-sm font-semibold text-white mb-1">Alert Trends by Module</div>
              <div className="text-xs text-slate-400 mb-3">
                Alerts detected across UPI, Mule, ATO, and Cross-Module engines
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.alert_trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis dataKey="date" tick={{ fill: "#94A3B8", fontSize: 11 }} />
                    <YAxis tick={{ fill: "#94A3B8", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#101827",
                        borderColor: "#334155",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="upi_fraud" name="UPI Fraud" stackId="a" fill="#38BDF8" />
                    <Bar dataKey="account_takeover" name="ATO" stackId="a" fill="#F97316" />
                    <Bar dataKey="money_mule" name="Mule" stackId="a" fill="#F59E0B" />
                    <Bar dataKey="cross_module" name="Cross-Module" stackId="a" fill="#8B5CF6" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-5 panel-surface p-5">
              <div className="text-sm font-semibold text-white mb-1">Risk Tier Breakdown</div>
              <div className="text-xs text-slate-400 mb-3">
                Distribution across filtered transactions
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.risk_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis dataKey="level" tick={{ fill: "#94A3B8", fontSize: 11 }} />
                    <YAxis tick={{ fill: "#94A3B8", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#101827",
                        borderColor: "#334155",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                      {data.risk_distribution.map((e) => (
                        <Cell key={e.level} fill={RISK_COLORS[e.level]?.hex || "#38BDF8"} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Honest Measured ML & Rule Evaluation */}
          <div className="panel-surface p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-violet-400" />
                  Synthetic Benchmark, Not Production Accuracy (Overlapping Split)
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  {data.model_evaluation.dataset_note}
                </p>
              </div>
              <div className="text-[11px] font-mono text-slate-300 bg-[#101827] border border-slate-800 px-3 py-1.5 rounded">
                Train(Normal): {data.model_evaluation.split_counts.train_normal_only} | Val:{" "}
                {data.model_evaluation.split_counts.validation} | Test:{" "}
                {data.model_evaluation.split_counts.test}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
              {(
                [
                  ["Rule + Statistical Baseline", data.model_evaluation.rule_statistical_only],
                  ["Unsupervised Isolation Forest", data.model_evaluation.isolation_forest_only],
                  ["Hybrid Combined Detector", data.model_evaluation.hybrid_detector],
                ] as const
              ).map(([label, m]) => (
                <div key={label} className="panel-subtle p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-white">{label}</span>
                    {m.pr_auc !== undefined && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300">
                        PR-AUC {(m.pr_auc * 100).toFixed(1)}%
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-3 gap-2 font-mono">
                    <div>
                      <div className="text-[10px] text-slate-400">Precision</div>
                      <div className="text-sm font-bold text-sky-300">
                        {(m.precision * 100).toFixed(1)}%
                      </div>
                      {m.precision_ci && (
                        <div className="text-[10px] text-slate-500">
                          [{(m.precision_ci[0] * 100).toFixed(0)}–
                          {(m.precision_ci[1] * 100).toFixed(0)}%]
                        </div>
                      )}
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">Recall</div>
                      <div className="text-sm font-bold text-emerald-300">
                        {(m.recall * 100).toFixed(1)}%
                      </div>
                      {m.recall_ci && (
                        <div className="text-[10px] text-slate-500">
                          [{(m.recall_ci[0] * 100).toFixed(0)}–{(m.recall_ci[1] * 100).toFixed(0)}%]
                        </div>
                      )}
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">F1-Score</div>
                      <div className="text-sm font-bold text-violet-300">
                        {(m.f1_score * 100).toFixed(1)}%
                      </div>
                      {m.f1_ci && (
                        <div className="text-[10px] text-slate-500">
                          [{(m.f1_ci[0] * 100).toFixed(0)}–{(m.f1_ci[1] * 100).toFixed(0)}%]
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-400 font-mono pt-1 border-t border-slate-800">
                    TP={m.confusion_matrix.tp} FP={m.confusion_matrix.fp} TN={m.confusion_matrix.tn}{" "}
                    FN={m.confusion_matrix.fn}
                    <br />
                    FPR: {(m.false_positive_rate * 100).toFixed(1)}% | FNR:{" "}
                    {(m.false_negative_rate * 100).toFixed(1)}%
                  </div>
                </div>
              ))}
            </div>
          </div>

          {data.held_out_evaluation && (
            <div className="panel-surface p-6 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Held-Out Database Time-Split (Synthetic Benchmark, Not Production Accuracy)
                  </h2>
                  <p className="text-xs text-slate-400 mt-0.5">
                    {data.held_out_evaluation.dataset_note ||
                      data.held_out_evaluation.reason ||
                      "Chronological 70/30 split evaluated on labeled persisted transactions"}
                  </p>
                </div>
                {data.held_out_evaluation.split_counts && (
                  <div className="text-[11px] font-mono text-slate-300 bg-[#101827] border border-slate-800 px-3 py-1.5 rounded">
                    Train: {data.held_out_evaluation.split_counts.train} | Held-Out Test:{" "}
                    {data.held_out_evaluation.split_counts.test}
                  </div>
                )}
              </div>

              {data.held_out_evaluation.available &&
              data.held_out_evaluation.normal_only_baseline &&
              data.held_out_evaluation.rule_filtered_baseline ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  {(
                    [
                      [
                        "Eval Harness Normal-Only Baseline (70/30 Held-Out)",
                        data.held_out_evaluation.normal_only_baseline,
                      ],
                      [
                        "Unsupervised Rule-Filtered Model (70/30 Held-Out)",
                        data.held_out_evaluation.rule_filtered_baseline,
                      ],
                    ] as const
                  ).map(([label, m]) => (
                    <div key={label} className="panel-subtle p-4 space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">{label}</span>
                        {m.pr_auc !== undefined && (
                          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300">
                            PR-AUC {(m.pr_auc * 100).toFixed(1)}%
                          </span>
                        )}
                      </div>
                      <div className="grid grid-cols-3 gap-2 font-mono">
                        <div>
                          <div className="text-[10px] text-slate-400">Precision</div>
                          <div className="text-sm font-bold text-sky-300">
                            {(m.precision * 100).toFixed(1)}%
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-slate-400">Recall</div>
                          <div className="text-sm font-bold text-emerald-300">
                            {(m.recall * 100).toFixed(1)}%
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] text-slate-400">F1-Score</div>
                          <div className="text-sm font-bold text-violet-300">
                            {(m.f1_score * 100).toFixed(1)}%
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-slate-400">
                  {data.held_out_evaluation.reason ||
                    "Insufficient labeled transactions in the current database for held-out evaluation."}
                </div>
              )}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
};
