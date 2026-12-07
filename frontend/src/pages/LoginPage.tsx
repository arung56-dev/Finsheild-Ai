import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Lock, Shield, UserCheck } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";

const DEMO_ROLES: { label: string; role: "admin" | "analyst" | "investigator" }[] = [
  { label: "Security Admin", role: "admin" },
  { label: "Fraud Analyst", role: "analyst" },
  { label: "Lead Investigator", role: "investigator" },
];

export const LoginPage: React.FC = () => {
  const { login, demoLogin, sessionExpired, clearSessionExpired } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const isDemoMode = import.meta.env.VITE_DEMO_MODE === "true";
  const showExpiredNotice = sessionExpired || searchParams.get("reason") === "session_expired";

  useEffect(() => {
    return () => {
      clearSessionExpired();
    };
  }, [clearSessionExpired]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(username, password);
      navigate("/app/overview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemoRole = async (role: "admin" | "analyst" | "investigator") => {
    setError(null);
    setSubmitting(true);
    try {
      await demoLogin(role);
      navigate("/app/overview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo login unavailable");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B1220] flex flex-col justify-center items-center px-4 py-12">
      <div className="w-full max-w-md space-y-6">
        <div className="flex items-center justify-between">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to overview
          </Link>
          {isDemoMode && (
            <span className="text-[11px] text-violet-300 bg-violet-500/10 border border-violet-500/25 px-2.5 py-0.5 rounded">
              Demo Mode Enabled
            </span>
          )}
        </div>

        <div className="panel-surface p-7 space-y-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-[#38BDF8]/15 border border-[#38BDF8]/40 flex items-center justify-center">
              <Shield className="w-5 h-5 text-[#38BDF8]" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">FinShield AI Console</h1>
              <p className="text-xs text-slate-400">
                Authenticate to access fraud intelligence workflows
              </p>
            </div>
          </div>

          {showExpiredNotice && (
            <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
              Your session has expired or been revoked. Please sign in again.
            </div>
          )}

          {error && (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5" htmlFor="username">
                Username
              </label>
              <input
                id="username"
                type="text"
                required
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg bg-[#0B1220] border border-slate-700 text-sm text-white focus:outline-none focus:border-[#38BDF8]"
                placeholder="Enter username"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5" htmlFor="password">
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg bg-[#0B1220] border border-slate-700 text-sm text-white focus:outline-none focus:border-[#38BDF8]"
                placeholder="Enter password"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full py-2.5 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] font-semibold text-sm flex items-center justify-center gap-2 transition-colors"
            >
              <Lock className="w-4 h-4" />
              {submitting ? "Signing in..." : "Sign In"}
            </button>
          </form>

          {isDemoMode && (
            <div className="pt-4 border-t border-slate-800 space-y-2.5">
              <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold flex items-center gap-1.5">
                <UserCheck className="w-3.5 h-3.5 text-[#38BDF8]" />
                Quick Demo Access (Dev Mode)
              </div>
              <div className="grid grid-cols-3 gap-2">
                {DEMO_ROLES.map((acc) => (
                  <button
                    key={acc.role}
                    type="button"
                    disabled={submitting}
                    onClick={() => handleDemoRole(acc.role)}
                    className="px-2.5 py-2 rounded-lg bg-[#101827] hover:bg-[#1E2D45] border border-slate-700/80 text-left transition-colors"
                  >
                    <div className="text-xs font-semibold text-slate-100">{acc.label}</div>
                    <div className="text-[10px] font-mono text-slate-400 mt-0.5">{acc.role}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
