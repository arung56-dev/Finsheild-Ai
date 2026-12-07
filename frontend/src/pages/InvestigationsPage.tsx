import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Download, FileSearch, Layers, MessageSquarePlus, Search } from "lucide-react";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { ModuleBadge, RiskBadge, StatusBadge } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest, downloadProtectedFile } from "../services/api";
import type { InvestigationDetail, InvestigationStatus, InvestigationSummary } from "../types";

export const InvestigationsPage: React.FC = () => {
  const { id: routeInvId } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { refreshTick, triggerRefresh } = useDemo();

  const [list, setList] = useState<InvestigationSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [detail, setDetail] = useState<InvestigationDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [newStatus, setNewStatus] = useState<InvestigationStatus>("Under Review");
  const [decisionSummary, setDecisionSummary] = useState("");
  const [updatingStatus, setUpdatingStatus] = useState(false);

  const [noteText, setNoteText] = useState("");
  const [noteTag, setNoteTag] = useState("Review");
  const [addingNote, setAddingNote] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search.trim());
    if (moduleFilter) params.set("module", moduleFilter);
    if (riskFilter) params.set("risk_level", riskFilter);
    if (statusFilter) params.set("status", statusFilter);
    try {
      const res = await apiRequest<{ total: number; items: InvestigationSummary[] }>(
        `/api/investigations?${params.toString()}`
      );
      setList(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigations");
    } finally {
      setLoadingList(false);
    }
  }, [search, moduleFilter, riskFilter, statusFilter]);

  const loadDetail = useCallback(async (invId: string) => {
    setLoadingDetail(true);
    setError(null);
    try {
      const res = await apiRequest<InvestigationDetail>(`/api/investigations/${invId}`);
      setDetail(res);
      setNewStatus(res.status);
      setDecisionSummary(res.decision_summary || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation dossier");
      setDetail(null);
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList, refreshTick]);

  useEffect(() => {
    if (routeInvId) {
      loadDetail(routeInvId);
    } else {
      setDetail(null);
    }
  }, [routeInvId, loadDetail, refreshTick]);

  const handleStatusUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setUpdatingStatus(true);
    try {
      const updated = await apiRequest<InvestigationDetail>(
        `/api/investigations/${detail.id}/status`,
        {
          method: "PATCH",
          body: JSON.stringify({
            status: newStatus,
            decision_summary: decisionSummary.trim() || null,
          }),
        }
      );
      setDetail(updated);
      triggerRefresh();
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update investigation status");
    } finally {
      setUpdatingStatus(false);
    }
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !noteText.trim()) return;
    setAddingNote(true);
    try {
      await apiRequest(`/api/investigations/${detail.id}/notes`, {
        method: "POST",
        body: JSON.stringify({
          note_text: noteText.trim(),
          decision_tag: noteTag,
        }),
      });
      setNoteText("");
      await loadDetail(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add investigator note");
    } finally {
      setAddingNote(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!detail) return;
    setDownloadingPdf(true);
    try {
      await downloadProtectedFile(
        `/api/investigations/${detail.id}/report/pdf`,
        `FinShield_Report_${detail.id}.pdf`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF generation failed");
    } finally {
      setDownloadingPdf(false);
    }
  };

  // Detail View when an investigation ID is selected
  if (routeInvId) {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => navigate("/app/investigations")}
            className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white"
          >
            <ArrowLeft className="w-4 h-4" />
            Back to Investigation Center
          </button>

          {detail && (
            <button
              type="button"
              disabled={downloadingPdf}
              onClick={handleDownloadPdf}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] text-xs font-semibold"
            >
              <Download className="w-4 h-4" />
              {downloadingPdf ? "Generating PDF..." : "Download PDF Dossier"}
            </button>
          )}
        </div>

        {error && (
          <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
            {error}
          </div>
        )}

        {loadingDetail || !detail ? (
          <div className="panel-surface p-10 text-center text-xs text-slate-400">
            Loading unified investigation dossier...
          </div>
        ) : (
          <div className="space-y-6">
            {/* Case Header */}
            <div className="panel-surface p-6 space-y-4">
              <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="font-mono text-sm font-bold text-[#38BDF8]">{detail.id}</span>
                    <StatusBadge status={detail.status} />
                    <RiskBadge level={detail.risk_level} score={detail.overall_risk_score} />
                  </div>
                  <h1 className="text-xl font-bold text-white">{detail.incident_title}</h1>
                  <div className="flex flex-wrap items-center gap-2">
                    {detail.modules_involved.map((m) => (
                      <ModuleBadge key={m} module={m} />
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3 shrink-0">
                  <div className="panel-subtle px-4 py-2.5 text-center">
                    <div className="text-[11px] text-slate-400">Overall Risk</div>
                    <div className="font-mono text-lg font-bold text-white">
                      {detail.overall_risk_score.toFixed(1)}
                    </div>
                  </div>
                  <div className="panel-subtle px-4 py-2.5 text-center">
                    <div className="text-[11px] text-slate-400">Correlation</div>
                    <div className="font-mono text-lg font-bold text-violet-300">
                      {detail.correlation_score.toFixed(0)}
                    </div>
                  </div>
                  <div className="panel-subtle px-4 py-2.5 text-center">
                    <div className="text-[11px] text-slate-400">Confidence</div>
                    <div className="font-mono text-lg font-bold text-sky-300">
                      {(detail.confidence * 100).toFixed(0)}%
                    </div>
                  </div>
                </div>
              </div>

              <div className="text-xs text-slate-300 pt-2 border-t border-slate-800">
                <span className="text-slate-400">Primary Account: </span>
                <span className="font-mono text-[#38BDF8] font-semibold">
                  {detail.primary_account_id}
                </span>
                <span className="mx-2 text-slate-600">|</span>
                <span className="text-slate-400">
                  Connected Accounts ({detail.related_account_ids.length}):{" "}
                </span>
                <span className="font-mono text-slate-200">
                  {detail.related_account_ids.join(", ")}
                </span>
              </div>
            </div>

            {/* Explainability Panel */}
            <ExplanationPanel
              explanation={detail.explanation}
              title="Cross-Module Intelligence Assessment"
            />

            {/* Timeline + Correlated Evidences */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <div className="lg:col-span-6 panel-surface p-5 space-y-3">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <Layers className="w-4 h-4 text-violet-400" />
                  Unified Chronological Incident Timeline
                </h2>
                {detail.timeline.length === 0 ? (
                  <div className="text-xs text-slate-400">No timeline events recorded.</div>
                ) : (
                  <div className="space-y-2.5 max-h-96 overflow-y-auto pr-1">
                    {detail.timeline.map((t, idx) => (
                      <div
                        key={idx}
                        className="p-3 rounded-lg bg-[#101827] border border-slate-800 space-y-1 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <ModuleBadge module={t.module} />
                          <span className="font-mono text-[11px] text-slate-400">
                            {t.timestamp.slice(0, 19).replace("T", " ")}
                          </span>
                        </div>
                        <div className="font-semibold text-slate-100">
                          {t.event_type}{" "}
                          <span className="font-mono text-[#38BDF8] text-[11px]">
                            ({t.reference_id})
                          </span>
                        </div>
                        <div className="text-slate-300">{t.summary}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="lg:col-span-6 panel-surface p-5 space-y-3">
                <h2 className="text-sm font-semibold text-white">
                  Correlated Evidence Records ({detail.evidences.length})
                </h2>
                <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
                  {detail.evidences.map((ev) => (
                    <div
                      key={ev.id}
                      className="p-3 rounded-lg bg-[#101827] border border-slate-800 space-y-1 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <ModuleBadge module={ev.module} />
                          <span className="font-mono text-[11px] text-slate-400">
                            {ev.reference_id}
                          </span>
                        </div>
                        <RiskBadge level={ev.severity} />
                      </div>
                      <div className="text-slate-200">{ev.description}</div>
                      <div className="text-[11px] text-slate-500 font-mono">
                        Weight: {ev.signal_weight.toFixed(2)} | Reliability:{" "}
                        {(ev.reliability_score * 100).toFixed(0)}%
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Status Disposition & Investigator Notes */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              <form
                onSubmit={handleStatusUpdate}
                className="lg:col-span-5 panel-surface p-5 space-y-4"
              >
                <h2 className="text-sm font-semibold text-white">
                  Case Disposition &amp; Status Workflow
                </h2>
                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block text-slate-300 mb-1">Investigation Status</label>
                    <select
                      value={newStatus}
                      onChange={(e) => setNewStatus(e.target.value as InvestigationStatus)}
                      className="w-full px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white"
                    >
                      <option value="New">New</option>
                      <option value="Under Review">Under Review</option>
                      <option value="Escalated">Escalated</option>
                      <option value="Resolved">Resolved</option>
                      <option value="False Positive">False Positive</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-slate-300 mb-1">Decision Summary</label>
                    <input
                      type="text"
                      value={decisionSummary}
                      onChange={(e) => setDecisionSummary(e.target.value)}
                      placeholder="e.g., Confirmed ATO + Mule pass-through; callback verification initiated"
                      className="w-full px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={updatingStatus}
                    className="w-full py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] font-semibold"
                  >
                    {updatingStatus ? "Saving..." : "Update Investigation Status"}
                  </button>
                </div>
              </form>

              <div className="lg:col-span-7 panel-surface p-5 space-y-4">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <MessageSquarePlus className="w-4 h-4 text-[#38BDF8]" />
                  Investigator Notes &amp; Audit Trail
                </h2>

                <form onSubmit={handleAddNote} className="flex flex-col sm:flex-row gap-2 text-xs">
                  <input
                    type="text"
                    required
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    placeholder="Record verification findings, customer callback outcome, or escalation rationale..."
                    className="flex-1 px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white"
                  />
                  <select
                    value={noteTag}
                    onChange={(e) => setNoteTag(e.target.value)}
                    className="px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-slate-200"
                  >
                    <option value="Review">Review</option>
                    <option value="Callback">Callback</option>
                    <option value="Escalated">Escalated</option>
                    <option value="Cleared">Cleared</option>
                  </select>
                  <button
                    type="submit"
                    disabled={addingNote}
                    className="px-4 py-2 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-600 text-white font-semibold"
                  >
                    {addingNote ? "Adding..." : "Add Note"}
                  </button>
                </form>

                <div className="space-y-2 max-h-48 overflow-y-auto">
                  {detail.notes.length === 0 ? (
                    <div className="text-xs text-slate-500">
                      No investigator notes recorded yet.
                    </div>
                  ) : (
                    detail.notes.map((n) => (
                      <div
                        key={n.id}
                        className="p-3 rounded-lg bg-[#101827] border border-slate-800 text-xs"
                      >
                        <div className="flex items-center justify-between text-[11px] text-slate-400">
                          <span className="font-semibold text-slate-200">{n.author_name}</span>
                          <span>
                            {n.decision_tag && (
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-sky-300 mr-2">
                                {n.decision_tag}
                              </span>
                            )}
                            {n.created_at.slice(0, 19).replace("T", " ")}
                          </span>
                        </div>
                        <p className="text-slate-300 mt-1">{n.note_text}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  // List View
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <FileSearch className="w-5 h-5 text-violet-400" />
          Investigation Management Center
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Unified case management correlating signals from UPI Fraud, Money Mule Networks, and
          Account Takeover modules
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      <div className="panel-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search Incident ID or Account ID (e.g., ACC-1024)..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-xs text-white focus:outline-none focus:border-[#38BDF8]"
            />
          </div>

          <select
            value={moduleFilter}
            onChange={(e) => setModuleFilter(e.target.value)}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200"
          >
            <option value="">All Modules</option>
            <option value="upi_fraud">UPI Fraud</option>
            <option value="money_mule">Money Mule Network</option>
            <option value="account_takeover">Account Takeover</option>
          </select>

          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200"
          >
            <option value="">All Risk Levels</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-[#0B1220] border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200"
          >
            <option value="">All Statuses</option>
            <option value="New">New</option>
            <option value="Under Review">Under Review</option>
            <option value="Escalated">Escalated</option>
            <option value="Resolved">Resolved</option>
            <option value="False Positive">False Positive</option>
          </select>

          <button
            type="button"
            onClick={() => {
              const exp = new URLSearchParams();
              if (search.trim()) exp.set("search", search.trim());
              if (moduleFilter) exp.set("module", moduleFilter);
              if (riskFilter) exp.set("risk_level", riskFilter);
              if (statusFilter) exp.set("status", statusFilter);
              downloadProtectedFile(
                `/api/investigations/export?${exp.toString()}`,
                "investigations_filtered.csv"
              );
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#0B1220] hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
          >
            <Download className="w-3.5 h-3.5 text-[#38BDF8]" />
            Export Filtered CSV
          </button>
        </div>

        <div className="overflow-x-auto">
          <table
            aria-label="Investigations case list"
            className="w-full text-left border-collapse text-xs"
          >
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                <th className="py-2.5 pr-4">Incident ID</th>
                <th className="py-2.5 pr-4">Primary Account</th>
                <th className="py-2.5 pr-4">Incident Title</th>
                <th className="py-2.5 pr-4">Modules Involved</th>
                <th className="py-2.5 pr-4">Correlation</th>
                <th className="py-2.5 pr-4">Risk</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 text-right">Dossier</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {loadingList ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-slate-400">
                    Loading investigations...
                  </td>
                </tr>
              ) : list.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-slate-400">
                    No investigations match your filters.
                  </td>
                </tr>
              ) : (
                list.map((inv) => (
                  <tr
                    key={inv.id}
                    onClick={() => navigate(`/app/investigations/${inv.id}`)}
                    className="hover:bg-slate-800/35 cursor-pointer"
                  >
                    <td className="py-3 pr-4 font-mono text-[#38BDF8] font-semibold">{inv.id}</td>
                    <td className="py-3 pr-4 font-mono text-white">{inv.primary_account_id}</td>
                    <td className="py-3 pr-4 text-slate-200 max-w-xs truncate">
                      {inv.incident_title}
                    </td>
                    <td className="py-3 pr-4">
                      <div className="flex flex-wrap gap-1">
                        {inv.modules_involved.map((m) => (
                          <ModuleBadge key={m} module={m} />
                        ))}
                      </div>
                    </td>
                    <td className="py-3 pr-4 font-mono text-violet-300">
                      {inv.correlation_score.toFixed(0)}/100
                    </td>
                    <td className="py-3 pr-4">
                      <RiskBadge level={inv.risk_level} score={inv.overall_risk_score} />
                    </td>
                    <td className="py-3 pr-4">
                      <StatusBadge status={inv.status} />
                    </td>
                    <td className="py-3 text-right">
                      <span className="text-[#38BDF8] hover:underline font-medium">Open Case</span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
