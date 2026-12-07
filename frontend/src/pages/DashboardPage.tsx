import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  FileSearch,
  GitFork,
  Layers,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ModuleBadge, RiskBadge, RISK_COLORS, StatusBadge } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest } from "../services/api";
import type { DashboardOverview } from "../types";

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const { refreshTick } = useDemo();
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    apiRequest<DashboardOverview>("/api/dashboard/overview")
      .then((res) => setData(res))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load dashboard"))
      .finally(() => setLoading(false));
  }, [refreshTick]);

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 bg-slate-800/70 rounded animate-pulse" />
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="h-24 panel-surface animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="panel-surface p-6 border-red-500/30 text-red-300 text-sm">
        Failed to load dashboard overview: {error}
      </div>
    );
  }

  if (!data) return null;
  const m = data.metrics;

  const kpis = [
    {
      label: "Transactions Analyzed",
      value: m.total_transactions.toLocaleString(),
      sub: `INR ${(m.total_transaction_value / 100000).toFixed(2)}L total`,
      icon: Activity,
      accent: "text-sky-400",
      onClick: () => navigate("/app/upi-fraud"),
    },
    {
      label: "Suspicious Transactions",
      value: m.suspicious_transactions.toLocaleString(),
      sub: "Flagged by Hybrid ML+Rules",
      icon: AlertTriangle,
      accent: "text-orange-400",
      onClick: () => navigate("/app/upi-fraud?flagged=true"),
    },
    {
      label: "Accounts Under Review",
      value: m.accounts_under_investigation.toLocaleString(),
      sub: `of ${m.total_accounts} simulated accounts`,
      icon: ShieldAlert,
      accent: "text-amber-400",
      onClick: () => navigate("/app/investigations"),
    },
    {
      label: "Mule Network Clusters",
      value: m.suspicious_network_clusters.toLocaleString(),
      sub: "NetworkX community clusters",
      icon: GitFork,
      accent: "text-amber-300",
      onClick: () => navigate("/app/money-mule"),
    },
    {
      label: "Account Takeover Alerts",
      value: m.account_takeover_alerts.toLocaleString(),
      sub: "Suspicious login/device events",
      icon: UserCheck,
      accent: "text-red-400",
      onClick: () => navigate("/app/account-takeover?suspicious=true"),
    },
    {
      label: "Active Investigations",
      value: m.active_investigations.toLocaleString(),
      sub: `${m.cross_module_incidents} cross-module correlated`,
      icon: FileSearch,
      accent: "text-violet-400",
      onClick: () => navigate("/app/investigations"),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Header & Quick Actions */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
            Financial Security Overview
          </h1>
          <p className="text-xs text-slate-400 mt-1">{data.data_source_note}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => navigate("/app/upi-fraud")}
            className="px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs font-medium text-slate-200 transition-colors"
          >
            Analyze Transactions
          </button>
          <button
            type="button"
            onClick={() => navigate("/app/money-mule")}
            className="px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs font-medium text-slate-200 transition-colors"
          >
            Explore Account Networks
          </button>
          <button
            type="button"
            onClick={() => navigate("/app/account-takeover")}
            className="px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs font-medium text-slate-200 transition-colors"
          >
            Review Login Alerts
          </button>
          <button
            type="button"
            onClick={() => navigate("/app/investigations")}
            className="px-3 py-1.5 rounded-lg bg-[#38BDF8]/15 hover:bg-[#38BDF8]/25 border border-[#38BDF8]/40 text-xs font-semibold text-[#38BDF8] transition-colors"
          >
            Open Investigations
          </button>
        </div>
      </div>

      {/* Data Coverage & Telemetry Origin Widget */}
      {data.data_coverage && (
        <div className="panel-surface p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4 text-xs">
          <div className="space-y-1">
            <div className="font-semibold text-white flex items-center gap-2">
              Cross-Bank Data Coverage:{" "}
              <span className="font-mono text-[#38BDF8]">
                {data.data_coverage.full_visibility_tx_pct}%
              </span>{" "}
              Full-Visibility Transactions
            </div>
            <p className="text-slate-400">{data.data_coverage.note}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0 font-mono">
            <span className="px-2.5 py-1 rounded bg-[#101827] border border-slate-700 text-slate-200">
              Full: {data.data_coverage.full_visibility_tx_count}/
              {data.data_coverage.total_transactions}
            </span>
            <span className="px-2.5 py-1 rounded bg-slate-700/40 border border-slate-600 text-slate-300">
              External Stubs: {data.data_coverage.external_stub_accounts}
            </span>
            <span className="px-2.5 py-1 rounded bg-violet-500/10 border border-violet-500/30 text-violet-300">
              Simulated: {data.data_coverage.simulated_tx_count}
            </span>
            <span className="px-2.5 py-1 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-300">
              Imported: {data.data_coverage.imported_tx_count}
            </span>
          </div>
        </div>
      )}

      {/* Top 6 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        {kpis.map((k) => {
          const Icon = k.icon;
          return (
            <button
              key={k.label}
              type="button"
              onClick={k.onClick}
              className="panel-surface p-4 text-left hover:border-slate-600 transition-colors group"
            >
              <div className="flex items-center justify-between">
                <Icon className={`w-4 h-4 ${k.accent}`} />
                <ArrowUpRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-slate-300" />
              </div>
              <div className="mt-3 text-2xl font-bold font-mono text-white">{k.value}</div>
              <div className="text-xs font-medium text-slate-300 mt-1">{k.label}</div>
              <div className="text-[11px] text-slate-500 mt-0.5 truncate">{k.sub}</div>
            </button>
          );
        })}
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 panel-surface p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-sm font-semibold text-white">
                Transaction Activity &amp; Suspicious Trends
              </h2>
              <p className="text-xs text-slate-400">
                Daily total transactions vs. flagged anomalies from live DB
              </p>
            </div>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.activity_trend}>
                <defs>
                  <linearGradient id="txTotalGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#38BDF8" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#38BDF8" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="txFlagGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#EF4444" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#EF4444" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="date" tick={{ fill: "#94A3B8", fontSize: 11 }} />
                <YAxis tick={{ fill: "#94A3B8", fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#101827",
                    borderColor: "#334155",
                    borderRadius: "8px",
                    fontSize: "12px",
                    color: "#F8FAFC",
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="total_count"
                  name="Total Txns"
                  stroke="#38BDF8"
                  fill="url(#txTotalGrad)"
                  strokeWidth={2}
                />
                <Area
                  type="monotone"
                  dataKey="flagged_count"
                  name="Flagged Txns"
                  stroke="#EF4444"
                  fill="url(#txFlagGrad)"
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-4 panel-surface p-5">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-white">Transaction Risk Distribution</h2>
            <p className="text-xs text-slate-400">
              Click any tier bar to inspect matching transactions
            </p>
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
                <Bar
                  dataKey="count"
                  name="Transactions"
                  radius={[6, 6, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    if (entry?.level) navigate(`/app/upi-fraud?risk=${entry.level}`);
                  }}
                >
                  {data.risk_distribution.map((entry) => (
                    <Cell key={entry.level} fill={RISK_COLORS[entry.level]?.hex || "#38BDF8"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Cross-Module Correlation & Network Overview */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 panel-surface p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Layers className="w-4 h-4 text-violet-400" />
              Cross-Module Correlated Investigations
            </h2>
            <button
              type="button"
              onClick={() => navigate("/app/investigations")}
              className="text-xs text-[#38BDF8] hover:underline"
            >
              View all cases
            </button>
          </div>

          {data.cross_module_summary.length === 0 ? (
            <p className="text-xs text-slate-400">
              No multi-module correlated incidents currently active.
            </p>
          ) : (
            <div className="space-y-2.5">
              {data.cross_module_summary.map((inv) => (
                <div
                  key={inv.id}
                  onClick={() => navigate(`/app/investigations/${inv.id}`)}
                  className="p-3.5 rounded-lg bg-[#101827] hover:bg-[#1E2D45]/70 border border-slate-800 cursor-pointer transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-xs text-[#38BDF8]">{inv.id}</span>
                      <StatusBadge status={inv.status} />
                      <RiskBadge level={inv.risk_level} score={inv.overall_risk_score} />
                    </div>
                    <div className="text-xs font-medium text-slate-100 truncate">
                      {inv.incident_title}
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {inv.modules_involved.map((mod) => (
                        <ModuleBadge key={mod} module={mod} />
                      ))}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-[11px] text-slate-400">Correlation</div>
                    <div className="font-mono text-sm font-bold text-violet-300">
                      {inv.correlation_score.toFixed(0)}/100
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 panel-surface p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <GitFork className="w-4 h-4 text-amber-400" />
              Suspicious Network Clusters
            </h2>
            <button
              type="button"
              onClick={() => navigate("/app/money-mule")}
              className="text-xs text-[#38BDF8] hover:underline"
            >
              Inspect graph
            </button>
          </div>

          {data.network_summary.length === 0 ? (
            <p className="text-xs text-slate-400">
              No suspicious clusters detected in current dataset.
            </p>
          ) : (
            <div className="space-y-2.5">
              {data.network_summary.map((clu) => (
                <div
                  key={clu.id}
                  onClick={() => navigate(`/app/money-mule?cluster=${clu.id}`)}
                  className="p-3.5 rounded-lg bg-[#101827] hover:bg-[#1E2D45]/70 border border-slate-800 cursor-pointer transition-colors space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-amber-300">{clu.id}</span>
                    <RiskBadge level={clu.risk_level} score={clu.network_risk_score} />
                  </div>
                  <div className="text-xs font-medium text-slate-100">{clu.cluster_name}</div>
                  <div className="text-[11px] text-slate-400">
                    {clu.account_count} accounts • {clu.patterns.join(" • ")}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Alerts Table */}
      <div className="panel-surface p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-white">Recent Fraud &amp; Security Alerts</h2>
            <p className="text-xs text-slate-400">
              Generated directly by backend detection engines
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                <th className="py-2.5 pr-4">Alert ID</th>
                <th className="py-2.5 pr-4">Module</th>
                <th className="py-2.5 pr-4">Account</th>
                <th className="py-2.5 pr-4">Description</th>
                <th className="py-2.5 pr-4">Risk</th>
                <th className="py-2.5 pr-4">Detection Time</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.recent_alerts.map((a) => (
                <tr key={a.id} className="hover:bg-slate-800/30">
                  <td className="py-2.5 pr-4 font-mono text-slate-300">{a.id}</td>
                  <td className="py-2.5 pr-4">
                    <ModuleBadge module={a.module} />
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-[#38BDF8]">{a.account_id}</td>
                  <td className="py-2.5 pr-4 text-slate-200 max-w-xs truncate">{a.title}</td>
                  <td className="py-2.5 pr-4">
                    <RiskBadge level={a.severity} score={a.risk_score} />
                  </td>
                  <td className="py-2.5 pr-4 font-mono text-slate-400">
                    {a.detected_at.slice(0, 19).replace("T", " ")}
                  </td>
                  <td className="py-2.5 pr-4">
                    <StatusBadge status={a.status} />
                  </td>
                  <td className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() =>
                        navigate(
                          a.investigation_id
                            ? `/app/investigations/${a.investigation_id}`
                            : "/app/investigations"
                        )
                      }
                      className="text-[#38BDF8] hover:underline font-medium"
                    >
                      View Investigation
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
