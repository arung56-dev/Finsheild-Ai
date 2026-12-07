import React, { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Building2,
  CreditCard,
  Laptop,
  Network,
  Search,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { ModuleBadge, RiskBadge, StatusBadge } from "../components/RiskBadge";
import { CardGridSkeleton, TableSkeleton } from "../components/Skeleton";
import { useDemo } from "../contexts/DemoContext";
import { useAccount360, useAccountsDirectory } from "../hooks/useQueries";

export const Account360Page: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { refreshTick } = useDemo();

  const [search, setSearch] = useState("");
  const [visFilter, setVisFilter] = useState("");
  const [page, setPage] = useState(1);

  const dirParams = useMemo(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "20" });
    if (search.trim()) p.set("search", search.trim());
    if (visFilter) p.set("visibility", visFilter);
    return p;
  }, [page, search, visFilter]);

  const { data: dirData, isLoading: dirLoading } = useAccountsDirectory(dirParams, refreshTick);
  const {
    data: detail,
    isLoading: detailLoading,
    error: detailError,
  } = useAccount360(id, refreshTick);

  if (id) {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => navigate("/app/accounts")}
            className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Account Directory
          </button>
        </div>

        {detailLoading ? (
          <div className="space-y-4">
            <CardGridSkeleton count={4} />
            <TableSkeleton rows={5} cols={5} />
          </div>
        ) : detailError ? (
          <div className="panel-surface p-5 text-xs text-red-300">
            {detailError instanceof Error ? detailError.message : "Failed to load account profile"}
          </div>
        ) : detail ? (
          <>
            {/* Profile Header */}
            <div className="panel-surface p-5 flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-lg font-bold text-[#38BDF8]">
                    {detail.account.id}
                  </span>
                  <RiskBadge level={detail.account.risk_level} score={detail.account.risk_score} />
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase border ${
                      detail.account.visibility === "external_stub"
                        ? "bg-slate-700/40 text-slate-300 border-slate-600 border-dashed"
                        : "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
                    }`}
                  >
                    {detail.account.visibility}
                  </span>
                  {detail.account.bank_code && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-violet-500/15 border border-violet-500/30 text-[10px] text-violet-200">
                      <Building2 className="w-3 h-3" /> {detail.account.bank_code}
                    </span>
                  )}
                </div>
                <div className="text-base font-semibold text-white">
                  {detail.account.holder_name}
                </div>
                <div className="text-xs text-slate-400 font-mono">
                  UPI: {detail.account.upi_id} | Type: {detail.account.account_type} | Home:{" "}
                  {detail.account.home_location}
                </div>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                <div className="panel-subtle px-3 py-2">
                  <div className="text-[10px] text-slate-400">Monthly Avg</div>
                  <div className="font-mono font-bold text-white">
                    INR {detail.account.avg_monthly_tx_amount.toLocaleString()}
                  </div>
                </div>
                <div className="panel-subtle px-3 py-2">
                  <div className="text-[10px] text-slate-400">Devices</div>
                  <div className="font-mono font-bold text-sky-300">{detail.devices.length}</div>
                </div>
                <div className="panel-subtle px-3 py-2">
                  <div className="text-[10px] text-slate-400">Open Alerts</div>
                  <div className="font-mono font-bold text-amber-300">{detail.alerts.length}</div>
                </div>
              </div>
            </div>

            {/* 1-Hop Mini Graph & Top Counterparties */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-5 panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white flex items-center gap-2">
                  <Network className="w-4 h-4 text-[#38BDF8]" />
                  1-Hop Counterparty Neighborhood ({detail.mini_graph.nodes.length} nodes)
                </div>
                <svg
                  viewBox="0 0 360 220"
                  className="w-full h-52 bg-[#0B1220] rounded-lg border border-slate-800"
                >
                  {(() => {
                    const peers = detail.mini_graph.nodes.filter((n) => !n.is_primary).slice(0, 10);
                    const coords: Record<string, { x: number; y: number }> = {
                      [detail.account.id]: { x: 180, y: 110 },
                    };
                    peers.forEach((p, idx) => {
                      const angle = (idx / Math.max(peers.length, 1)) * Math.PI * 2;
                      coords[p.id] = {
                        x: 180 + Math.cos(angle) * 115,
                        y: 110 + Math.sin(angle) * 78,
                      };
                    });
                    return (
                      <>
                        {detail.mini_graph.edges.map((e, i) => {
                          const s = coords[e.source];
                          const t = coords[e.target];
                          if (!s || !t) return null;
                          return (
                            <line
                              key={`${e.source}-${e.target}-${i}`}
                              x1={s.x}
                              y1={s.y}
                              x2={t.x}
                              y2={t.y}
                              stroke={e.risk_score >= 55 ? "#EF4444" : "#38BDF8"}
                              strokeOpacity={0.55}
                              strokeWidth={Math.min(4, 1 + e.tx_count * 0.4)}
                            />
                          );
                        })}
                        {Object.entries(coords).map(([nid, pt]) => {
                          const nodeObj = detail.mini_graph.nodes.find((n) => n.id === nid);
                          const isPrimary = nid === detail.account.id;
                          const isStub = nodeObj?.visibility === "external_stub";
                          return (
                            <g
                              key={nid}
                              onClick={() => !isPrimary && navigate(`/app/accounts/${nid}`)}
                              className={!isPrimary ? "cursor-pointer" : ""}
                            >
                              <circle
                                cx={pt.x}
                                cy={pt.y}
                                r={isPrimary ? 18 : 11}
                                fill={isPrimary ? "#38BDF8" : isStub ? "#475569" : "#1E293B"}
                                stroke={isStub ? "#94A3B8" : "#38BDF8"}
                                strokeDasharray={isStub ? "3,2" : undefined}
                                strokeWidth={2}
                              />
                              <text
                                x={pt.x}
                                y={pt.y + (isPrimary ? 29 : 21)}
                                textAnchor="middle"
                                fill="#CBD5E1"
                                fontSize="9"
                              >
                                {nid}
                              </text>
                            </g>
                          );
                        })}
                      </>
                    );
                  })()}
                </svg>
              </div>

              <div className="lg:col-span-7 panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white flex items-center gap-2">
                  <CreditCard className="w-4 h-4 text-violet-400" />
                  Top Counterparties
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400 text-[11px] uppercase">
                        <th className="py-2 pr-3">Account</th>
                        <th className="py-2 pr-3">Visibility</th>
                        <th className="py-2 pr-3">Sent</th>
                        <th className="py-2 pr-3">Received</th>
                        <th className="py-2">Total Vol (INR)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {detail.top_counterparties.map((cp) => (
                        <tr key={cp.account_id}>
                          <td className="py-2 pr-3 font-mono">
                            <Link
                              to={`/app/accounts/${cp.account_id}`}
                              className="text-[#38BDF8] hover:underline"
                            >
                              {cp.account_id}
                            </Link>
                            <div className="text-[10px] text-slate-400 font-sans">
                              {cp.holder_name}
                            </div>
                          </td>
                          <td className="py-2 pr-3 text-[11px] text-slate-300">
                            {cp.visibility} {cp.bank_code ? `(${cp.bank_code})` : ""}
                          </td>
                          <td className="py-2 pr-3 font-mono">{cp.sent_count}</td>
                          <td className="py-2 pr-3 font-mono">{cp.recv_count}</td>
                          <td className="py-2 font-mono text-white">
                            INR {cp.total_volume.toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* Devices & Investigations */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white flex items-center gap-2">
                  <Laptop className="w-4 h-4 text-emerald-400" />
                  Registered Devices ({detail.devices.length})
                </div>
                <div className="space-y-2 text-xs">
                  {detail.devices.map((d) => (
                    <div
                      key={d.id}
                      className="panel-subtle p-3 flex items-center justify-between gap-3"
                    >
                      <div>
                        <div className="font-semibold text-white">{d.device_name}</div>
                        <div className="text-slate-400 font-mono text-[11px]">
                          {d.device_fingerprint} | {d.os} / {d.browser}
                        </div>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                          d.is_trusted
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-red-500/15 text-red-300"
                        }`}
                      >
                        {d.is_trusted ? "Trusted" : "Untrusted"}
                      </span>
                    </div>
                  ))}
                  {detail.devices.length === 0 && (
                    <div className="text-xs text-slate-400">No registered devices recorded.</div>
                  )}
                </div>
              </div>

              <div className="panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-amber-400" />
                  Related Investigations &amp; Clusters
                </div>
                <div className="space-y-2 text-xs">
                  {detail.investigations.map((inv) => (
                    <Link
                      key={inv.id}
                      to={`/app/investigations/${inv.id}`}
                      className="block panel-subtle p-3 hover:border-[#38BDF8]/50 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[#38BDF8] font-semibold">{inv.id}</span>
                        <div className="flex items-center gap-2">
                          <RiskBadge level={inv.risk_level} score={inv.overall_risk_score} />
                          <StatusBadge status={inv.status} />
                        </div>
                      </div>
                      <div className="text-slate-200 mt-1">{inv.incident_title}</div>
                      <div className="flex gap-1.5 mt-1.5">
                        {inv.modules_involved.map((m) => (
                          <ModuleBadge key={m} module={m} />
                        ))}
                      </div>
                    </Link>
                  ))}
                  {detail.investigations.length === 0 && (
                    <div className="text-xs text-slate-400">
                      No linked investigations for this account.
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Login History & Recent Transactions */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white flex items-center gap-2">
                  <UserCheck className="w-4 h-4 text-sky-400" />
                  Recent Login Events
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400 text-[11px] uppercase">
                        <th className="py-2 pr-3">Time</th>
                        <th className="py-2 pr-3">Location</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2">Risk</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {detail.login_history.map((l) => (
                        <tr key={l.id}>
                          <td className="py-2 pr-3 font-mono text-[11px] text-slate-300">
                            {l.timestamp.slice(0, 16).replace("T", " ")}
                          </td>
                          <td className="py-2 pr-3 text-slate-200">{l.approx_location}</td>
                          <td className="py-2 pr-3">{l.login_status}</td>
                          <td className="py-2">
                            <RiskBadge level={l.risk_level} score={l.risk_score} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="panel-surface p-5 space-y-3">
                <div className="text-sm font-semibold text-white">Recent Transactions</div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="border-b border-slate-800 text-slate-400 text-[11px] uppercase">
                        <th className="py-2 pr-3">TXN</th>
                        <th className="py-2 pr-3">Counterparty</th>
                        <th className="py-2 pr-3">Amount</th>
                        <th className="py-2">Risk</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {detail.recent_transactions.map((t) => {
                        const peer =
                          t.direction === "outbound" ? t.receiver_account_id : t.sender_account_id;
                        return (
                          <tr key={t.id}>
                            <td className="py-2 pr-3 font-mono text-[#38BDF8]">{t.id}</td>
                            <td className="py-2 pr-3 font-mono">
                              <span className="text-slate-400 mr-1">
                                {t.direction === "outbound" ? "->" : "<-"}
                              </span>
                              <Link
                                to={`/app/accounts/${peer}`}
                                className="text-sky-300 hover:underline"
                              >
                                {peer}
                              </Link>
                            </td>
                            <td className="py-2 pr-3 font-mono text-white">
                              INR {t.amount.toLocaleString()}
                            </td>
                            <td className="py-2">
                              <RiskBadge level={t.risk_level} score={t.risk_score} />
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </>
        ) : null}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <UserCheck className="w-5 h-5 text-[#38BDF8]" />
          Account 360 Intelligence Directory
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Inspect full-visibility customer accounts and external cross-bank counterparty stubs
        </p>
      </div>

      <div className="panel-surface p-4 flex flex-wrap items-center gap-3 text-xs">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search account ID, holder name, UPI handle, city..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            className="w-full pl-8 pr-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-slate-200 focus:outline-none focus:border-[#38BDF8]"
          />
        </div>
        <select
          aria-label="Filter by visibility"
          value={visFilter}
          onChange={(e) => {
            setVisFilter(e.target.value);
            setPage(1);
          }}
          className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
        >
          <option value="">All Visibilities</option>
          <option value="full">Full Visibility</option>
          <option value="external_stub">External Bank Stubs</option>
          <option value="partial">Partial</option>
        </select>
      </div>

      {dirLoading ? (
        <TableSkeleton rows={8} cols={6} />
      ) : dirData ? (
        <div className="panel-surface overflow-x-auto">
          <table
            aria-label="Accounts directory table"
            className="w-full text-left border-collapse text-xs"
          >
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                <th className="py-3 px-4">Account ID</th>
                <th className="py-3 px-4">Holder / UPI</th>
                <th className="py-3 px-4">Visibility</th>
                <th className="py-3 px-4">Location</th>
                <th className="py-3 px-4">Risk</th>
                <th className="py-3 px-4">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {dirData.items.map((acc) => (
                <tr key={acc.id} className="hover:bg-slate-800/30">
                  <td className="py-3 px-4 font-mono font-semibold text-[#38BDF8]">{acc.id}</td>
                  <td className="py-3 px-4">
                    <div className="text-white font-medium">{acc.holder_name}</div>
                    <div className="text-[11px] text-slate-400 font-mono">{acc.upi_id}</div>
                  </td>
                  <td className="py-3 px-4">
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[11px]">
                      {acc.visibility} {acc.bank_code ? `(${acc.bank_code})` : ""}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-slate-300">{acc.home_location}</td>
                  <td className="py-3 px-4">
                    <RiskBadge level={acc.risk_level} score={acc.risk_score} />
                  </td>
                  <td className="py-3 px-4">
                    <Link
                      to={`/app/accounts/${acc.id}`}
                      className="text-[#38BDF8] hover:underline font-semibold"
                    >
                      Open 360 -&gt;
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="px-4 py-3 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Page {dirData.pagination.page} of {dirData.pagination.total_pages} (
              {dirData.pagination.total} accounts)
            </span>
            <div className="flex gap-2">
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
                disabled={page >= dirData.pagination.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1 rounded bg-[#0B1220] border border-slate-700 disabled:opacity-40 text-slate-200"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
};
