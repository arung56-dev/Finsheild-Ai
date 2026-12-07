import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BellRing, Clock, Search, ShieldAlert, UserCheck2 } from "lucide-react";
import { ModuleBadge, RiskBadge, StatusBadge } from "../components/RiskBadge";
import { TableSkeleton } from "../components/Skeleton";
import { useAuth } from "../contexts/AuthContext";
import { useDemo } from "../contexts/DemoContext";
import { useToast } from "../contexts/ToastContext";
import { useAlertAssignees, useAlertQueue, useInvalidateAlerts } from "../hooks/useQueries";
import { apiRequest } from "../services/api";

const SLA_STYLE: Record<string, string> = {
  overdue: "bg-red-500/15 text-red-300 border-red-500/35",
  due_soon: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  closed: "bg-slate-700/40 text-slate-400 border-slate-600/40",
};

export const AlertQueuePage: React.FC = () => {
  const { user } = useAuth();
  const { refreshTick } = useDemo();
  const { pushToast } = useToast();
  const invalidateAlerts = useInvalidateAlerts();

  const [search, setSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [assigneeFilter, setAssigneeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);

  const params = useMemo(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "20" });
    if (search.trim()) p.set("search", search.trim());
    if (moduleFilter) p.set("module", moduleFilter);
    if (severityFilter) p.set("severity", severityFilter);
    if (statusFilter) p.set("status", statusFilter);
    if (assigneeFilter === "unassigned") p.set("unassigned_only", "true");
    else if (assigneeFilter) p.set("assigned_to_id", assigneeFilter);
    return p;
  }, [page, search, moduleFilter, severityFilter, statusFilter, assigneeFilter]);

  const { data, isLoading, error } = useAlertQueue(params, refreshTick);
  const { data: assigneesData } = useAlertAssignees();

  const canEscalateOrResolve = user?.role === "admin" || user?.role === "investigator";

  const handleAssign = async (alertId: string, val: string) => {
    try {
      await apiRequest(`/api/alerts/${alertId}/assign`, {
        method: "PATCH",
        body: JSON.stringify({ assigned_to_id: val ? Number(val) : null }),
      });
      pushToast(`Updated assignee for ${alertId}`, "success");
      invalidateAlerts();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Failed to assign alert", "error");
    }
  };

  const handleBulkStatus = async (status: string) => {
    if (selectedIds.length === 0) return;
    setBulkBusy(true);
    try {
      await apiRequest("/api/alerts/bulk-status", {
        method: "POST",
        body: JSON.stringify({ alert_ids: selectedIds, status }),
      });
      pushToast(`Marked ${selectedIds.length} alert(s) as ${status}`, "success");
      setSelectedIds([]);
      invalidateAlerts();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Bulk update failed", "error");
    } finally {
      setBulkBusy(false);
    }
  };

  const toggleAll = (checked: boolean) => {
    if (!data) return;
    setSelectedIds(checked ? data.items.map((a) => a.id) : []);
  };

  const toggleOne = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <BellRing className="w-5 h-5 text-[#38BDF8]" />
            Fraud Triage &amp; SLA Alert Queue
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Cross-module alert ownership, SLA breach tracking, and bulk investigator disposition
          </p>
        </div>
      </div>

      {/* KPI Cards */}
      {data && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400">Open Alerts</div>
            <div className="text-2xl font-bold text-white mt-1">{data.kpis.open_count}</div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400 flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5 text-red-400" /> SLA Overdue
            </div>
            <div className="text-2xl font-bold text-red-400 mt-1">{data.kpis.overdue_count}</div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400 flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-400" /> Critical Open
            </div>
            <div className="text-2xl font-bold text-amber-300 mt-1">{data.kpis.critical_open}</div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400 flex items-center gap-1.5">
              <UserCheck2 className="w-3.5 h-3.5 text-sky-400" /> Assigned to Me
            </div>
            <div className="text-2xl font-bold text-[#38BDF8] mt-1">{data.kpis.assigned_to_me}</div>
          </div>
        </div>
      )}

      {/* Filter & Bulk Action Toolbar */}
      <div className="panel-surface p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search alert ID, account ID, title..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              className="w-full pl-8 pr-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-slate-200 focus:outline-none focus:border-[#38BDF8]"
            />
          </div>
          <select
            aria-label="Filter by module"
            value={moduleFilter}
            onChange={(e) => {
              setModuleFilter(e.target.value);
              setPage(1);
            }}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
          >
            <option value="">All Modules</option>
            <option value="upi_fraud">UPI Fraud</option>
            <option value="money_mule">Money Mule</option>
            <option value="account_takeover">Account Takeover</option>
            <option value="cross_module">Cross-Module</option>
          </select>
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setPage(1);
            }}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
          >
            <option value="">All Severities</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="New">New</option>
            <option value="Under Review">Under Review</option>
            <option value="Escalated">Escalated</option>
            <option value="Resolved">Resolved</option>
            <option value="False Positive">False Positive</option>
          </select>
          <select
            aria-label="Filter by assignee"
            value={assigneeFilter}
            onChange={(e) => {
              setAssigneeFilter(e.target.value);
              setPage(1);
            }}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-slate-200"
          >
            <option value="">All Assignees</option>
            <option value="unassigned">Unassigned Only</option>
            {assigneesData?.items.map((u) => (
              <option key={u.id} value={String(u.id)}>
                {u.username} ({u.role})
              </option>
            ))}
          </select>
        </div>

        {selectedIds.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-[#38BDF8]/10 border border-[#38BDF8]/30 text-xs">
            <span className="text-sky-200 font-medium">{selectedIds.length} alert(s) selected</span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={bulkBusy}
                onClick={() => handleBulkStatus("Under Review")}
                className="px-2.5 py-1 rounded bg-[#172235] border border-slate-600 text-slate-100 hover:bg-slate-800"
              >
                Mark Under Review
              </button>
              {canEscalateOrResolve && (
                <>
                  <button
                    type="button"
                    disabled={bulkBusy}
                    onClick={() => handleBulkStatus("Escalated")}
                    className="px-2.5 py-1 rounded bg-orange-500/20 border border-orange-500/40 text-orange-200 hover:bg-orange-500/30"
                  >
                    Escalate
                  </button>
                  <button
                    type="button"
                    disabled={bulkBusy}
                    onClick={() => handleBulkStatus("Resolved")}
                    className="px-2.5 py-1 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 hover:bg-emerald-500/30"
                  >
                    Resolve
                  </button>
                  <button
                    type="button"
                    disabled={bulkBusy}
                    onClick={() => handleBulkStatus("False Positive")}
                    className="px-2.5 py-1 rounded bg-slate-700 border border-slate-600 text-slate-200 hover:bg-slate-600"
                  >
                    False Positive
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="panel-surface p-4 text-xs text-red-300 border-red-500/40">
          {error instanceof Error ? error.message : "Failed to load alerts"}
        </div>
      )}

      {isLoading ? (
        <TableSkeleton rows={6} cols={7} />
      ) : data ? (
        <div className="panel-surface overflow-x-auto">
          <table
            aria-label="Fraud alert triage queue"
            className="w-full text-left border-collapse text-xs"
          >
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                <th className="py-3 px-3">
                  <input
                    type="checkbox"
                    aria-label="Select all alerts on page"
                    checked={data.items.length > 0 && selectedIds.length === data.items.length}
                    onChange={(e) => toggleAll(e.target.checked)}
                  />
                </th>
                <th className="py-3 px-3">Alert / Title</th>
                <th className="py-3 px-3">Module</th>
                <th className="py-3 px-3">Account</th>
                <th className="py-3 px-3">Severity</th>
                <th className="py-3 px-3">SLA</th>
                <th className="py-3 px-3">Status</th>
                <th className="py-3 px-3">Assignee</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.items.map((a) => (
                <tr key={a.id} className="hover:bg-slate-800/30">
                  <td className="py-3 px-3">
                    <input
                      type="checkbox"
                      aria-label={`Select alert ${a.id}`}
                      checked={selectedIds.includes(a.id)}
                      onChange={() => toggleOne(a.id)}
                    />
                  </td>
                  <td className="py-3 px-3">
                    <div className="font-mono text-[#38BDF8] font-semibold">{a.id}</div>
                    <div className="text-slate-200 max-w-xs truncate">{a.title}</div>
                  </td>
                  <td className="py-3 px-3">
                    <ModuleBadge module={a.module} />
                  </td>
                  <td className="py-3 px-3">
                    <Link
                      to={`/app/accounts/${a.account_id}`}
                      className="font-mono text-sky-300 hover:underline"
                    >
                      {a.account_id}
                    </Link>
                  </td>
                  <td className="py-3 px-3">
                    <RiskBadge level={a.severity} score={a.risk_score} />
                  </td>
                  <td className="py-3 px-3">
                    <span
                      className={`inline-block px-2 py-0.5 rounded border text-[10px] font-semibold uppercase ${
                        SLA_STYLE[a.sla_status] || SLA_STYLE.ok
                      }`}
                    >
                      {a.sla_status.replace("_", " ")}
                    </span>
                  </td>
                  <td className="py-3 px-3">
                    <StatusBadge status={a.status} />
                  </td>
                  <td className="py-3 px-3">
                    <select
                      aria-label={`Assign ${a.id}`}
                      value={a.assigned_to_id ? String(a.assigned_to_id) : ""}
                      onChange={(e) => handleAssign(a.id, e.target.value)}
                      className="bg-[#0B1220] border border-slate-700 rounded px-2 py-1 text-slate-200 text-[11px]"
                    >
                      <option value="">Unassigned</option>
                      {assigneesData?.items.map((u) => (
                        <option key={u.id} value={String(u.id)}>
                          {u.username}
                        </option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
              {data.items.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-slate-400">
                    No alerts match the current filter criteria.
                  </td>
                </tr>
              )}
            </tbody>
          </table>

          <div className="px-4 py-3 border-t border-slate-800 flex items-center justify-between text-xs text-slate-400">
            <span>
              Page {data.pagination.page} of {data.pagination.total_pages} ({data.pagination.total}{" "}
              alerts)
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
                disabled={page >= data.pagination.total_pages}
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
