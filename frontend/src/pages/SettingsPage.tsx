import React, { useEffect, useState } from "react";
import { Cpu, Database, Lock, RefreshCw, Settings, ShieldCheck, Sliders } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { useDemo } from "../contexts/DemoContext";
import { useToast } from "../contexts/ToastContext";
import { useConstraintsInfo } from "../hooks/useQueries";
import { apiRequest } from "../services/api";

interface AuditLogEntry {
  id: number;
  username: string;
  action: string;
  resource_type: string;
  resource_id: string;
  details: string;
  timestamp: string;
}

export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const { refreshTick, triggerRefresh } = useDemo();
  const { pushToast } = useToast();
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [logError, setLogError] = useState<string | null>(null);
  const [retraining, setRetraining] = useState(false);

  const { data: constraints, isLoading: loadingCfg } = useConstraintsInfo(refreshTick);

  useEffect(() => {
    if (user && (user.role === "admin" || user.role === "investigator")) {
      apiRequest<AuditLogEntry[]>("/api/audit-logs")
        .then((res) => setLogs(res))
        .catch((err) =>
          setLogError(err instanceof Error ? err.message : "Failed to load audit logs")
        );
    }
  }, [user, refreshTick]);

  const handleRetrain = async () => {
    setRetraining(true);
    try {
      const meta = await apiRequest<{ version?: string; sample_count?: number }>(
        "/api/upi/retrain",
        {
          method: "POST",
        }
      );
      pushToast(
        `IsolationForest model retrained (${meta.version || "updated"}, ${meta.sample_count || 0} samples)`,
        "success"
      );
      triggerRefresh();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Retrain failed", "error");
    } finally {
      setRetraining(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <Settings className="w-5 h-5 text-[#38BDF8]" />
          Platform Settings, Constraints &amp; Audit Trail
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Role-based access controls, persisted ML lifecycle, live detection thresholds, and
          security audit log
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="panel-surface p-5 space-y-3 text-xs">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Lock className="w-4 h-4 text-[#38BDF8]" />
            Active Session &amp; Role Scope
          </div>
          {user && (
            <div className="panel-subtle p-4 space-y-1.5">
              <div>
                <span className="text-slate-400">Operator: </span>
                <span className="text-white font-semibold">{user.full_name}</span>
              </div>
              <div>
                <span className="text-slate-400">Username: </span>
                <span className="font-mono text-sky-300">{user.username}</span>
              </div>
              <div>
                <span className="text-slate-400">Role: </span>
                <span className="uppercase font-semibold text-violet-300">{user.role}</span>
              </div>
            </div>
          )}
        </div>

        <div className="panel-surface p-5 space-y-3 text-xs">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
            Simulation &amp; Integration Disclosure
          </div>
          <p className="text-slate-300 leading-relaxed">
            FinShield AI supports both <strong>Simulated Demonstration Telemetry</strong> and{" "}
            <strong>Imported Institution CSV Datasets</strong>. External counterparties without
            local profiles auto-create <span className="font-mono text-sky-300">external_stub</span>{" "}
            accounts and reduce confidence accordingly. Production deployment enforces non-default
            secrets, PostgreSQL persistence, and Alembic schema checks.
          </p>
        </div>
      </div>

      {/* Persisted ML Model Lifecycle & Schema Status */}
      {constraints && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
          <div className="panel-surface p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="text-sm font-semibold text-white flex items-center gap-2">
                <Cpu className="w-4 h-4 text-violet-400" />
                UPI IsolationForest Model Lifecycle
              </div>
              {user?.role === "admin" && (
                <button
                  type="button"
                  disabled={retraining}
                  onClick={handleRetrain}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] font-semibold"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${retraining ? "animate-spin" : ""}`} />
                  {retraining ? "Retraining..." : "Retrain Model"}
                </button>
              )}
            </div>
            <div className="panel-subtle p-4 grid grid-cols-2 gap-2 font-mono">
              <div>
                <span className="text-slate-400">Status: </span>
                <span className="text-emerald-300">
                  {constraints.model_info?.is_trained ? "Persisted & Ready" : "Not Persisted"}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Version: </span>
                <span className="text-sky-300">
                  {String(constraints.model_info?.version || "n/a")}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Training Mode: </span>
                <span className="text-slate-200">
                  {String(constraints.model_info?.training_mode || "n/a")}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Samples: </span>
                <span className="text-slate-200">
                  {String(constraints.model_info?.sample_count ?? 0)}
                </span>
              </div>
            </div>
          </div>

          <div className="panel-surface p-5 space-y-3">
            <div className="text-sm font-semibold text-white flex items-center gap-2">
              <Database className="w-4 h-4 text-sky-400" />
              Database Migration &amp; Environment Status
            </div>
            <div className="panel-subtle p-4 grid grid-cols-2 gap-2 font-mono">
              <div>
                <span className="text-slate-400">Environment: </span>
                <span className="text-white">{constraints.environment}</span>
              </div>
              <div>
                <span className="text-slate-400">Alembic Status: </span>
                <span
                  className={constraints.alembic.is_at_head ? "text-emerald-300" : "text-amber-300"}
                >
                  {constraints.alembic.is_at_head ? "At Head" : "Sync Pending"}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Current Rev: </span>
                <span className="text-sky-300">
                  {constraints.alembic.current_revision || "none"}
                </span>
              </div>
              <div>
                <span className="text-slate-400">Head Rev: </span>
                <span className="text-slate-200">
                  {constraints.alembic.head_revision || "none"}
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Live Detection Constraints & Thresholds */}
      <div className="panel-surface p-5 space-y-3 text-xs">
        <div className="text-sm font-semibold text-white flex items-center gap-2">
          <Sliders className="w-4 h-4 text-amber-400" />
          Live Detection Thresholds &amp; Operational Limits
        </div>
        {loadingCfg || !constraints ? (
          <div className="text-slate-400">Loading system constraints...</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {[
              {
                title: "Risk Tiers & Imports",
                entries: { ...constraints.risk_tiers, ...constraints.imports },
              },
              { title: "UPI & ATO Scoring", entries: { ...constraints.upi, ...constraints.ato } },
              {
                title: "Mule Graph & Correlation",
                entries: { ...constraints.mule, ...constraints.correlation },
              },
            ].map((grp) => (
              <div key={grp.title} className="panel-subtle p-3.5 space-y-2">
                <div className="font-semibold text-sky-300">{grp.title}</div>
                <div className="space-y-1 font-mono text-[11px] max-h-48 overflow-y-auto pr-1">
                  {Object.entries(grp.entries).map(([k, v]) => (
                    <div
                      key={k}
                      className="flex justify-between gap-2 border-b border-slate-800/50 pb-0.5"
                    >
                      <span className="text-slate-400 truncate">{k}</span>
                      <span className="text-slate-100 shrink-0">{String(v)}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="panel-surface p-5 space-y-3">
        <div className="text-sm font-semibold text-white">
          Security &amp; Investigation Audit Logs
        </div>
        {user?.role === "analyst" ? (
          <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/25 rounded-lg p-3">
            Audit logs are restricted to Administrator and Lead Investigator roles.
          </div>
        ) : logError ? (
          <div className="text-xs text-red-300">{logError}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400 uppercase text-[11px]">
                  <th className="py-2 pr-4">Timestamp</th>
                  <th className="py-2 pr-4">User</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Resource</th>
                  <th className="py-2">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td className="py-2 pr-4 font-mono text-slate-400">
                      {l.timestamp.slice(0, 19).replace("T", " ")}
                    </td>
                    <td className="py-2 pr-4 font-mono text-[#38BDF8]">{l.username}</td>
                    <td className="py-2 pr-4 font-mono text-slate-200">{l.action}</td>
                    <td className="py-2 pr-4 font-mono text-slate-300">
                      {l.resource_type}:{l.resource_id}
                    </td>
                    <td className="py-2 text-slate-400">{l.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
