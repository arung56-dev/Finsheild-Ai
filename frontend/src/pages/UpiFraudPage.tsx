import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Activity, ArrowUpDown, Download, Plus, Search, X } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { RiskBadge, StatusBadge } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest, downloadProtectedFile } from "../services/api";
import type { TransactionDetailResponse, TransactionItem } from "../types";

interface UpiListResponse {
  analytics: {
    total_transactions: number;
    total_value: number;
    flagged_transactions: number;
    risk_distribution: { level: string; count: number }[];
    volume_trend: { date: string; count: number; flagged: number; amount: number }[];
  };
  pagination: { page: number; page_size: number; total: number; total_pages: number };
  items: TransactionItem[];
}

export const UpiFraudPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const { refreshTick, triggerRefresh } = useDemo();

  const [data, setData] = useState<UpiListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [riskLevel, setRiskLevel] = useState(searchParams.get("risk") || "");
  const [flaggedOnly, setFlaggedOnly] = useState(searchParams.get("flagged") === "true");
  const [sortBy, setSortBy] = useState<"timestamp" | "amount" | "risk_score">("timestamp");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);

  const [selectedTxId, setSelectedTxId] = useState<string | null>(null);
  const [txDetail, setTxDetail] = useState<TransactionDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Simulate Transaction Modal state
  const [showSimModal, setShowSimModal] = useState(false);
  const [simSender, setSimSender] = useState("ACC-1042");
  const [simReceiver, setSimReceiver] = useState("ACC-1115");
  const [simAmount, setSimAmount] = useState("48000");
  const [simType, setSimType] = useState<"P2P" | "P2M" | "TRANSFER">("P2P");
  const [simLocation, setSimLocation] = useState("Bengaluru, IN");
  const [simLateNight, setSimLateNight] = useState(true);
  const [simSubmitting, setSimSubmitting] = useState(false);
  const [simFeedback, setSimFeedback] = useState<string | null>(null);

  const loadTransactions = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({
      page: String(page),
      page_size: "20",
      sort_by: sortBy,
      sort_dir: sortDir,
      flagged_only: String(flaggedOnly),
    });
    if (search.trim()) params.set("search", search.trim());
    if (riskLevel) params.set("risk_level", riskLevel);

    try {
      const res = await apiRequest<UpiListResponse>(`/api/upi/transactions?${params.toString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load transactions");
    } finally {
      setLoading(false);
    }
  }, [page, sortBy, sortDir, flaggedOnly, search, riskLevel]);

  useEffect(() => {
    loadTransactions();
  }, [loadTransactions, refreshTick]);

  const openTransactionDetail = async (txId: string) => {
    setSelectedTxId(txId);
    setDetailLoading(true);
    try {
      const detail = await apiRequest<TransactionDetailResponse>(`/api/upi/transactions/${txId}`);
      setTxDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load transaction details");
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSimulateTx = async (e: React.FormEvent) => {
    e.preventDefault();
    setSimSubmitting(true);
    setSimFeedback(null);
    const now = new Date();
    if (simLateNight) {
      now.setUTCHours(2, 15, 0, 0);
    }
    try {
      const res = await apiRequest<{
        transaction_id: string;
        risk_score: number;
        risk_level: string;
        is_flagged: boolean;
      }>("/api/upi/transactions", {
        method: "POST",
        body: JSON.stringify({
          sender_account_id: simSender.trim(),
          receiver_account_id: simReceiver.trim(),
          amount: Number(simAmount),
          tx_type: simType,
          channel: "UPI",
          location: simLocation,
          timestamp: now.toISOString(),
        }),
      });
      setSimFeedback(
        `Scored ${res.transaction_id}: ${res.risk_level} Risk (${res.risk_score.toFixed(1)}/100)${
          res.is_flagged ? " — Flagged & correlated" : ""
        }`
      );
      setShowSimModal(false);
      triggerRefresh();
      await loadTransactions();
      await openTransactionDetail(res.transaction_id);
    } catch (err) {
      setSimFeedback(err instanceof Error ? err.message : "Transaction submission failed");
    } finally {
      setSimSubmitting(false);
    }
  };

  const toggleSort = (field: "timestamp" | "amount" | "risk_score") => {
    if (sortBy === field) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(field);
      setSortDir("desc");
    }
    setPage(1);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Activity className="w-5 h-5 text-[#38BDF8]" />
            Module 1: AI-Powered UPI Fraud Detection
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Hybrid Statistical Baseline + Rule Engine + Unsupervised Isolation Forest scoring over
            simulated UPI telemetry
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowSimModal(true)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 text-[#0B1220] text-xs font-semibold transition-colors"
        >
          <Plus className="w-4 h-4" />
          Simulate &amp; Score Transaction
        </button>
      </div>

      {simFeedback && (
        <div className="px-4 py-2.5 rounded-lg bg-sky-500/10 border border-sky-500/30 text-xs text-sky-200 flex items-center justify-between">
          <span>{simFeedback}</span>
          <button type="button" onClick={() => setSimFeedback(null)}>
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {/* Analytics Row */}
      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-4 grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-1 gap-3">
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Total Transactions</div>
              <div className="text-2xl font-bold font-mono text-white mt-1">
                {data.analytics.total_transactions.toLocaleString()}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Total Transaction Value</div>
              <div className="text-2xl font-bold font-mono text-sky-300 mt-1">
                INR{" "}
                {data.analytics.total_value.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </div>
            </div>
            <div className="panel-surface p-4">
              <div className="text-xs text-slate-400">Flagged Suspicious Transactions</div>
              <div className="text-2xl font-bold font-mono text-red-400 mt-1">
                {data.analytics.flagged_transactions.toLocaleString()}
              </div>
            </div>
          </div>

          <div className="lg:col-span-8 panel-surface p-5">
            <div className="text-sm font-semibold text-white mb-1">
              UPI Volume &amp; Anomaly Trend
            </div>
            <div className="text-xs text-slate-400 mb-3">
              Daily volume compared with flagged suspicious transfers
            </div>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.analytics.volume_trend}>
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
                  <Area
                    type="monotone"
                    dataKey="count"
                    name="Total"
                    stroke="#38BDF8"
                    fill="#38BDF8"
                    fillOpacity={0.18}
                  />
                  <Area
                    type="monotone"
                    dataKey="flagged"
                    name="Flagged"
                    stroke="#EF4444"
                    fill="#EF4444"
                    fillOpacity={0.28}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Filters + Table */}
      <div className="panel-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="relative flex-1 min-w-[220px] max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search Tx ID, Sender, Receiver (e.g., ACC-1024)..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-xs text-white focus:outline-none focus:border-[#38BDF8]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Filter by risk level"
              value={riskLevel}
              onChange={(e) => {
                setRiskLevel(e.target.value);
                setPage(1);
              }}
              className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200"
            >
              <option value="">All Risk Levels</option>
              <option value="Critical">Critical</option>
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>

            <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-xs text-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={flaggedOnly}
                onChange={(e) => {
                  setFlaggedOnly(e.target.checked);
                  setPage(1);
                }}
                className="accent-[#38BDF8]"
              />
              Flagged Only
            </label>

            <button
              type="button"
              onClick={() => {
                const exp = new URLSearchParams({
                  dataset: "transactions",
                  flagged_only: String(flaggedOnly),
                });
                if (riskLevel) exp.set("risk_level", riskLevel);
                downloadProtectedFile(
                  `/api/analytics/export-csv?${exp.toString()}`,
                  "upi_transactions_filtered.csv"
                );
              }}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#0B1220] hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
            >
              <Download className="w-3.5 h-3.5 text-[#38BDF8]" />
              Export Filtered CSV
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table
            aria-label="UPI transactions risk table"
            className="w-full text-left border-collapse text-xs"
          >
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                <th className="py-2.5 pr-4">Tx ID</th>
                <th className="py-2.5 pr-4">Sender</th>
                <th className="py-2.5 pr-4">Receiver</th>
                <th className="py-2.5 pr-4">
                  <button
                    type="button"
                    onClick={() => toggleSort("amount")}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Amount <ArrowUpDown className="w-3 h-3" />
                  </button>
                </th>
                <th className="py-2.5 pr-4">Type</th>
                <th className="py-2.5 pr-4">
                  <button
                    type="button"
                    onClick={() => toggleSort("timestamp")}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Timestamp <ArrowUpDown className="w-3 h-3" />
                  </button>
                </th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 pr-4">
                  <button
                    type="button"
                    onClick={() => toggleSort("risk_score")}
                    className="inline-flex items-center gap-1 hover:text-white"
                  >
                    Risk Score <ArrowUpDown className="w-3 h-3" />
                  </button>
                </th>
                <th className="py-2.5 pr-4">Confidence</th>
                <th className="py-2.5 pr-4">Source</th>
                <th className="py-2.5 text-right">Inspect</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loading && !data ? (
                <tr>
                  <td colSpan={10} className="py-8 text-center text-slate-400">
                    Loading transactions...
                  </td>
                </tr>
              ) : data?.items.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-8 text-center text-slate-400">
                    No transactions match current filters.
                  </td>
                </tr>
              ) : (
                data?.items.map((tx) => (
                  <tr
                    key={tx.id}
                    onClick={() => openTransactionDetail(tx.id)}
                    className={`cursor-pointer transition-colors ${
                      selectedTxId === tx.id ? "bg-[#38BDF8]/10" : "hover:bg-slate-800/35"
                    }`}
                  >
                    <td className="py-2.5 pr-4 font-mono text-slate-200">{tx.id}</td>
                    <td className="py-2.5 pr-4 font-mono text-[#38BDF8]">{tx.sender_account_id}</td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">
                      {tx.receiver_account_id}
                    </td>
                    <td className="py-2.5 pr-4 font-mono font-semibold text-white">
                      INR{" "}
                      {tx.amount.toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </td>
                    <td className="py-2.5 pr-4 text-slate-300">
                      {tx.channel} / {tx.tx_type}
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-400">
                      {tx.timestamp.slice(0, 19).replace("T", " ")}
                    </td>
                    <td className="py-2.5 pr-4">
                      <StatusBadge status={tx.status} />
                    </td>
                    <td className="py-2.5 pr-4">
                      <RiskBadge level={tx.risk_level} score={tx.risk_score} />
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-300">
                      {(tx.confidence * 100).toFixed(0)}%
                    </td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-medium border ${
                          tx.is_simulated
                            ? "bg-violet-500/10 text-violet-300 border-violet-500/30"
                            : "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
                        }`}
                      >
                        {tx.is_simulated
                          ? "Simulated data"
                          : `Imported (${tx.data_source || "csv"})`}
                      </span>
                    </td>
                    <td className="py-2.5 text-right">
                      <span className="text-[#38BDF8] hover:underline font-medium">Analyze</span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {data && (
          <div className="flex items-center justify-between pt-2 border-t border-slate-800 text-xs text-slate-400">
            <span>
              Showing page {data.pagination.page} of {data.pagination.total_pages} (
              {data.pagination.total} matching)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1 rounded bg-[#0B1220] border border-slate-700 disabled:opacity-40 text-slate-200"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= data.pagination.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1 rounded bg-[#0B1220] border border-slate-700 disabled:opacity-40 text-slate-200"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Transaction Investigation Detail Drawer */}
      {selectedTxId && (
        <div
          role="region"
          aria-label={`Transaction details for ${selectedTxId}`}
          className="panel-surface p-6 space-y-5 border-[#38BDF8]/40"
        >
          <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
            <div>
              <div className="text-xs uppercase tracking-wider text-[#38BDF8] font-semibold">
                Transaction Investigation Inspector
              </div>
              <h2 className="text-lg font-bold text-white mt-0.5 font-mono">{selectedTxId}</h2>
            </div>
            <button
              type="button"
              aria-label="Close transaction inspector"
              onClick={() => {
                setSelectedTxId(null);
                setTxDetail(null);
              }}
              className="p-1.5 rounded-lg bg-[#101827] border border-slate-700 text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {detailLoading || !txDetail ? (
            <div className="py-8 text-center text-xs text-slate-400">
              Loading transaction analysis...
            </div>
          ) : (
            <div className="space-y-5">
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                <div className="panel-subtle p-3">
                  <div className="text-[11px] text-slate-400">Combined Risk</div>
                  <div className="mt-1">
                    <RiskBadge
                      level={txDetail.transaction.risk_level}
                      score={txDetail.transaction.risk_score}
                    />
                  </div>
                </div>
                <div className="panel-subtle p-3">
                  <div className="text-[11px] text-slate-400">Confidence</div>
                  <div className="font-mono text-base font-bold text-white mt-1">
                    {(txDetail.transaction.confidence * 100).toFixed(0)}%
                  </div>
                </div>
                <div className="panel-subtle p-3">
                  <div className="text-[11px] text-slate-400">Rule+Stat Score</div>
                  <div className="font-mono text-base font-bold text-sky-300 mt-1">
                    {txDetail.transaction.rule_score.toFixed(1)}
                  </div>
                </div>
                <div className="panel-subtle p-3">
                  <div className="text-[11px] text-slate-400">IsolationForest Score</div>
                  <div className="font-mono text-base font-bold text-violet-300 mt-1">
                    {txDetail.transaction.ml_anomaly_score.toFixed(1)}
                  </div>
                </div>
                <div className="panel-subtle p-3">
                  <div className="text-[11px] text-slate-400">Amount</div>
                  <div className="font-mono text-base font-bold text-white mt-1">
                    INR {txDetail.transaction.amount.toLocaleString()}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                {txDetail.sender && (
                  <div className="panel-subtle p-4 space-y-1">
                    <div className="font-semibold text-sky-300">
                      Sender Account: {txDetail.sender.id}
                    </div>
                    <div className="text-slate-200">
                      {txDetail.sender.holder_name} ({txDetail.sender.upi_id})
                    </div>
                    <div className="text-slate-400">
                      Home: {txDetail.sender.home_location} • Monthly Avg: INR{" "}
                      {txDetail.sender.avg_monthly_tx_amount.toLocaleString()}
                    </div>
                  </div>
                )}
                {txDetail.receiver && (
                  <div className="panel-subtle p-4 space-y-1">
                    <div className="font-semibold text-amber-300">
                      Recipient Account: {txDetail.receiver.id}
                    </div>
                    <div className="text-slate-200">
                      {txDetail.receiver.holder_name} ({txDetail.receiver.upi_id})
                    </div>
                    <div className="text-slate-400">
                      Home: {txDetail.receiver.home_location} • Status: {txDetail.receiver.status}
                    </div>
                  </div>
                )}
              </div>

              {(txDetail.transaction.explanation.sender_signals ||
                txDetail.transaction.explanation.counterparty_signals) && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  {txDetail.transaction.explanation.sender_signals && (
                    <div className="panel-subtle p-4 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sky-300">Sender Behavior Signals</span>
                        <span className="font-mono text-white">
                          Score: {txDetail.transaction.explanation.sender_signals.score.toFixed(1)}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Visibility: {txDetail.transaction.explanation.sender_signals.visibility}
                      </div>
                      {txDetail.transaction.explanation.sender_signals.factors.map((f, i) => (
                        <div key={i} className="text-slate-300">
                          • {f.factor} (+{f.weight})
                        </div>
                      ))}
                    </div>
                  )}
                  {txDetail.transaction.explanation.counterparty_signals && (
                    <div className="panel-subtle p-4 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-amber-300">
                          Counterparty Network Signals
                        </span>
                        <span className="font-mono text-white">
                          Score:{" "}
                          {txDetail.transaction.explanation.counterparty_signals.score.toFixed(1)}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Visibility:{" "}
                        {txDetail.transaction.explanation.counterparty_signals.visibility}
                      </div>
                      {txDetail.transaction.explanation.counterparty_signals.factors.length > 0 ? (
                        txDetail.transaction.explanation.counterparty_signals.factors.map(
                          (f, i) => (
                            <div key={i} className="text-slate-300">
                              • {f.factor} (+{f.weight})
                            </div>
                          )
                        )
                      ) : (
                        <div className="text-slate-400">
                          No elevated counterparty signals / stub visibility.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              <ExplanationPanel explanation={txDetail.transaction.explanation} />

              {txDetail.timeline.length > 0 && (
                <div className="panel-subtle p-4 space-y-2">
                  <div className="text-xs font-semibold text-slate-200">
                    Related Account Event Timeline
                  </div>
                  <div className="space-y-1.5">
                    {txDetail.timeline.map((item) => (
                      <div
                        key={item.tx_id}
                        className={`flex items-center justify-between gap-3 px-3 py-2 rounded text-xs ${
                          item.is_current
                            ? "bg-sky-500/15 border border-sky-500/30 text-white"
                            : "bg-[#172235]/60 text-slate-300"
                        }`}
                      >
                        <span className="font-mono text-[11px] text-slate-400">
                          {item.timestamp.slice(0, 19).replace("T", " ")}
                        </span>
                        <span className="font-mono text-[#38BDF8]">{item.tx_id}</span>
                        <span className="flex-1 truncate">{item.summary}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Simulate Transaction Modal */}
      {showSimModal && (
        <div
          className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sim-tx-modal-title"
          onKeyDown={(e) => {
            if (e.key === "Escape") setShowSimModal(false);
          }}
        >
          <div className="panel-surface w-full max-w-md p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 id="sim-tx-modal-title" className="text-base font-bold text-white">
                Simulate &amp; Analyze UPI Transaction
              </h3>
              <button
                type="button"
                aria-label="Close simulate transaction modal"
                onClick={() => setShowSimModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
            <form onSubmit={handleSimulateTx} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Sender Account ID</label>
                  <input
                    type="text"
                    required
                    value={simSender}
                    onChange={(e) => setSimSender(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Receiver Account ID</label>
                  <input
                    type="text"
                    required
                    value={simReceiver}
                    onChange={(e) => setSimReceiver(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Amount (INR)</label>
                  <input
                    type="number"
                    min="1"
                    step="0.01"
                    required
                    value={simAmount}
                    onChange={(e) => setSimAmount(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Type</label>
                  <select
                    value={simType}
                    onChange={(e) => setSimType(e.target.value as "P2P" | "P2M" | "TRANSFER")}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white"
                  >
                    <option value="P2P">P2P</option>
                    <option value="P2M">P2M</option>
                    <option value="TRANSFER">TRANSFER</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Simulated Location</label>
                <input
                  type="text"
                  value={simLocation}
                  onChange={(e) => setSimLocation(e.target.value)}
                  className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white"
                />
              </div>
              <label className="flex items-center gap-2 text-slate-300">
                <input
                  type="checkbox"
                  checked={simLateNight}
                  onChange={(e) => setSimLateNight(e.target.checked)}
                  className="accent-[#38BDF8]"
                />
                Simulate off-hours timestamp (02:15 UTC)
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowSimModal(false)}
                  className="px-3.5 py-2 rounded bg-[#101827] border border-slate-700 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={simSubmitting}
                  className="px-4 py-2 rounded bg-[#38BDF8] text-[#0B1220] font-semibold"
                >
                  {simSubmitting ? "Scoring..." : "Ingest & Score"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
