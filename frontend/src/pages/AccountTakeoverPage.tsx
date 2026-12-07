import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Laptop, Plus, Search, ShieldCheck, UserCheck, X } from "lucide-react";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { RiskBadge, StatusBadge } from "../components/RiskBadge";
import { useDemo } from "../contexts/DemoContext";
import { apiRequest } from "../services/api";
import type { Explanation, LoginEventItem } from "../types";

interface LoginListResponse {
  stats: {
    total_logins: number;
    suspicious_logins: number;
    failed_attempts: number;
    unrecognized_device_events: number;
    registered_devices: number;
  };
  pagination: { page: number; page_size: number; total: number; total_pages: number };
  items: LoginEventItem[];
}

interface AccountAtoIntel {
  account_id: string;
  account_holder: string;
  home_location: string;
  peak_ato_risk_score: number;
  peak_ato_risk_level: string;
  peak_explanation: Explanation;
  devices: {
    id: number;
    device_fingerprint: string;
    device_name: string;
    os: string;
    browser: string;
    is_trusted: boolean;
    last_seen: string;
  }[];
  newly_detected_devices: {
    device_fingerprint: string;
    device_name: string;
    browser: string;
    first_seen_ip: string;
    approx_location: string;
    risk_score: number;
  }[];
  events: {
    timestamp: string;
    category: string;
    event_kind: string;
    reference_id: string;
    title: string;
    detail: string;
    risk_score: number;
    risk_level: string;
    is_suspicious: boolean;
  }[];
}

export const AccountTakeoverPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const { refreshTick, triggerRefresh } = useDemo();

  const [data, setData] = useState<LoginListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [suspiciousOnly, setSuspiciousOnly] = useState(searchParams.get("suspicious") === "true");
  const [page, setPage] = useState(1);

  const [selectedAccountId, setSelectedAccountId] = useState<string>("ACC-1024");
  const [intel, setIntel] = useState<AccountAtoIntel | null>(null);

  // Simulate Login Modal
  const [showSimModal, setShowSimModal] = useState(false);
  const [simAccount, setSimAccount] = useState("ACC-1024");
  const [simDevice, setSimDevice] = useState("Unknown Desktop Linux");
  const [simFingerprint, setSimFingerprint] = useState("FP-NEW-991");
  const [simIp, setSimIp] = useState("185.220.101.14");
  const [simLocation, setSimLocation] = useState("Delhi, IN");
  const [simStatus, setSimStatus] = useState<"success" | "failed" | "mfa_challenge">("success");
  const [simSubmitting, setSimSubmitting] = useState(false);

  const loadLogins = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({
      page: String(page),
      page_size: "18",
      suspicious_only: String(suspiciousOnly),
    });
    if (search.trim()) params.set("search", search.trim());
    try {
      const res = await apiRequest<LoginListResponse>(`/api/ato/logins?${params.toString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load login events");
    } finally {
      setLoading(false);
    }
  }, [page, suspiciousOnly, search]);

  const loadAccountIntel = useCallback(async (accId: string) => {
    try {
      const res = await apiRequest<AccountAtoIntel>(`/api/ato/accounts/${accId}/intelligence`);
      setIntel(res);
    } catch {
      setIntel(null);
    }
  }, []);

  useEffect(() => {
    loadLogins();
  }, [loadLogins, refreshTick]);

  useEffect(() => {
    if (selectedAccountId) loadAccountIntel(selectedAccountId);
  }, [selectedAccountId, loadAccountIntel, refreshTick]);

  const handleSimulateLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setSimSubmitting(true);
    try {
      await apiRequest("/api/ato/logins", {
        method: "POST",
        body: JSON.stringify({
          account_id: simAccount.trim(),
          device_fingerprint: simFingerprint.trim(),
          device_name: simDevice.trim(),
          browser: "Firefox 124",
          ip_address: simIp.trim(),
          approx_location: simLocation.trim(),
          latitude: simLocation.includes("Delhi") ? 28.6139 : 19.076,
          longitude: simLocation.includes("Delhi") ? 77.209 : 72.8777,
          login_status: simStatus,
          auth_method: "password",
        }),
      });
      setShowSimModal(false);
      setSelectedAccountId(simAccount.trim());
      triggerRefresh();
      await loadLogins();
      await loadAccountIntel(simAccount.trim());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to ingest login event");
    } finally {
      setSimSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <UserCheck className="w-5 h-5 text-orange-400" />
            Module 3: Intelligent Account Takeover Detection
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Simulated login telemetry analysis: device novelty, failed login bursts, travel
            feasibility, and post-login transfers
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowSimModal(true)}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 text-[#0B1220] text-xs font-semibold"
        >
          <Plus className="w-4 h-4" />
          Simulate Login Event
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {data && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400">Monitored Logins</div>
            <div className="text-2xl font-bold font-mono text-white mt-1">
              {data.stats.total_logins}
            </div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400">Suspicious Logins</div>
            <div className="text-2xl font-bold font-mono text-red-400 mt-1">
              {data.stats.suspicious_logins}
            </div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400">Failed Attempts</div>
            <div className="text-2xl font-bold font-mono text-amber-400 mt-1">
              {data.stats.failed_attempts}
            </div>
          </div>
          <div className="panel-surface p-4">
            <div className="text-xs text-slate-400">Unrecognized Device Events</div>
            <div className="text-2xl font-bold font-mono text-orange-400 mt-1">
              {data.stats.unrecognized_device_events}
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* Login Events Table */}
        <div className="xl:col-span-7 panel-surface p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search Account ID, IP, Location, Device..."
                className="w-full pl-9 pr-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-xs text-white focus:outline-none focus:border-[#38BDF8]"
              />
            </div>

            <label className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-xs text-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={suspiciousOnly}
                onChange={(e) => {
                  setSuspiciousOnly(e.target.checked);
                  setPage(1);
                }}
                className="accent-[#38BDF8]"
              />
              Suspicious Only
            </label>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                  <th className="py-2 pr-3">Account</th>
                  <th className="py-2 pr-3">Device &amp; Browser</th>
                  <th className="py-2 pr-3">IP / Location</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Timestamp</th>
                  <th className="py-2">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {loading && !data ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-slate-400">
                      Loading login telemetry...
                    </td>
                  </tr>
                ) : (
                  data?.items.map((l) => (
                    <tr
                      key={l.id}
                      onClick={() => setSelectedAccountId(l.account_id)}
                      className={`cursor-pointer transition-colors ${
                        selectedAccountId === l.account_id
                          ? "bg-[#38BDF8]/10"
                          : "hover:bg-slate-800/35"
                      }`}
                    >
                      <td className="py-2.5 pr-3 font-mono text-[#38BDF8]">{l.account_id}</td>
                      <td className="py-2.5 pr-3">
                        <div className="text-slate-100">{l.device_name}</div>
                        <div className="text-[11px] text-slate-400">
                          {l.browser} • {l.is_known_device ? "Known" : "Unseen Device"}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="font-mono text-slate-300">{l.ip_address}</div>
                        <div className="text-[11px] text-slate-400">{l.approx_location}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge status={l.login_status} />
                        <div className="text-[10px] text-slate-500 mt-0.5">{l.auth_method}</div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-400">
                        {l.timestamp.slice(0, 16).replace("T", " ")}
                      </td>
                      <td className="py-2.5">
                        <RiskBadge level={l.risk_level} score={l.risk_score} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {data && (
            <div className="flex items-center justify-between pt-2 border-t border-slate-800 text-xs text-slate-400">
              <span>
                Page {data.pagination.page} of {data.pagination.total_pages}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="px-3 py-1 rounded bg-[#0B1220] border border-slate-700 disabled:opacity-40 text-slate-200"
                >
                  Prev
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

        {/* Account Device & Timeline Intelligence */}
        <div className="xl:col-span-5 space-y-4">
          {intel ? (
            <div className="panel-surface p-5 space-y-4">
              <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-3">
                <div>
                  <div className="font-mono text-xs text-[#38BDF8]">{intel.account_id}</div>
                  <div className="text-base font-bold text-white">{intel.account_holder}</div>
                  <div className="text-xs text-slate-400">Baseline Home: {intel.home_location}</div>
                </div>
                <RiskBadge level={intel.peak_ato_risk_level} score={intel.peak_ato_risk_score} />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="panel-subtle p-3 space-y-1.5">
                  <div className="font-semibold text-emerald-300 flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5" />
                    Known Trusted Devices ({intel.devices.length})
                  </div>
                  {intel.devices.map((d) => (
                    <div key={d.id} className="text-[11px] text-slate-300">
                      • {d.device_name} ({d.os})
                    </div>
                  ))}
                </div>

                <div className="panel-subtle p-3 space-y-1.5">
                  <div className="font-semibold text-orange-300 flex items-center gap-1.5">
                    <Laptop className="w-3.5 h-3.5" />
                    Newly Detected Devices ({intel.newly_detected_devices.length})
                  </div>
                  {intel.newly_detected_devices.length === 0 ? (
                    <div className="text-[11px] text-slate-500">
                      No unrecognized devices observed.
                    </div>
                  ) : (
                    intel.newly_detected_devices.slice(0, 3).map((d, idx) => (
                      <div key={idx} className="text-[11px] text-orange-200">
                        • {d.device_name} — {d.approx_location} ({d.first_seen_ip})
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Security Event Timeline */}
              <div className="panel-subtle p-3.5 space-y-2">
                <div className="text-xs font-semibold text-white">
                  Chronological Security Event Timeline
                </div>
                <div className="max-h-60 overflow-y-auto space-y-2 pr-1">
                  {intel.events.map((ev, idx) => (
                    <div
                      key={idx}
                      className={`p-2.5 rounded border text-xs ${
                        ev.is_suspicious
                          ? "bg-red-500/10 border-red-500/30"
                          : "bg-[#172235]/60 border-slate-800"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] text-slate-400">
                          {ev.timestamp.slice(0, 19).replace("T", " ")}
                        </span>
                        <RiskBadge level={ev.risk_level} score={ev.risk_score} />
                      </div>
                      <div className="font-medium text-slate-100 mt-1">{ev.title}</div>
                      <div className="text-[11px] text-slate-400 mt-0.5">{ev.detail}</div>
                    </div>
                  ))}
                </div>
              </div>

              {intel.peak_explanation?.summary && (
                <ExplanationPanel
                  explanation={intel.peak_explanation}
                  title="Peak Takeover Risk Explanation"
                />
              )}
            </div>
          ) : (
            <div className="panel-surface p-8 text-center text-xs text-slate-400">
              Select a login event row to view device intelligence and timeline.
            </div>
          )}
        </div>
      </div>

      {/* Simulate Login Modal */}
      {showSimModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="panel-surface w-full max-w-md p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Simulate Login Event</h3>
              <button
                type="button"
                onClick={() => setShowSimModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleSimulateLogin} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-300 mb-1">Account ID</label>
                <input
                  type="text"
                  required
                  value={simAccount}
                  onChange={(e) => setSimAccount(e.target.value)}
                  className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Device Name</label>
                  <input
                    type="text"
                    required
                    value={simDevice}
                    onChange={(e) => setSimDevice(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Fingerprint</label>
                  <input
                    type="text"
                    required
                    value={simFingerprint}
                    onChange={(e) => setSimFingerprint(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Simulated IP / Network ID</label>
                  <input
                    type="text"
                    required
                    value={simIp}
                    onChange={(e) => setSimIp(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">Approx. Location</label>
                  <input
                    type="text"
                    required
                    value={simLocation}
                    onChange={(e) => setSimLocation(e.target.value)}
                    className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white"
                  />
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Login Status</label>
                <select
                  value={simStatus}
                  onChange={(e) =>
                    setSimStatus(e.target.value as "success" | "failed" | "mfa_challenge")
                  }
                  className="w-full px-3 py-2 rounded bg-[#0B1220] border border-slate-700 text-white"
                >
                  <option value="success">success</option>
                  <option value="failed">failed</option>
                  <option value="mfa_challenge">mfa_challenge</option>
                </select>
              </div>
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
                  {simSubmitting ? "Evaluating..." : "Ingest & Score"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
