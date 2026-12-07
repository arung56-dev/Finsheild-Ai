import React from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Database,
  GitFork,
  Layers,
  Shield,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";

export const LandingPage: React.FC = () => {
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#F8FAFC]">
      <header className="sticky top-0 z-30 bg-[#0B1220]/90 backdrop-blur border-b border-slate-800/80">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-[#38BDF8]/15 border border-[#38BDF8]/40 flex items-center justify-center">
              <Shield className="w-5 h-5 text-[#38BDF8]" />
            </div>
            <div>
              <span className="text-base font-bold tracking-tight text-white">FinShield AI</span>
              <span className="hidden sm:inline-block ml-2.5 text-[11px] px-2 py-0.5 rounded border border-slate-700 text-slate-400">
                Cross-Channel Fraud Intelligence
              </span>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-7 text-sm text-slate-300">
            <a href="#workflow" className="hover:text-white transition-colors">
              How It Works
            </a>
            <a href="#modules" className="hover:text-white transition-colors">
              Core Modules
            </a>
            <a href="#data-honesty" className="hover:text-white transition-colors">
              Data &amp; Telemetry
            </a>
          </nav>

          <Link
            to={user ? "/app/overview" : "/login"}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 text-[#0B1220] font-semibold text-sm transition-colors"
          >
            {user ? "Open Console" : "Sign In to Console"}
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="max-w-7xl mx-auto px-6 pt-16 pb-16 lg:pt-24 lg:pb-20 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#172235] border border-slate-700/80 text-xs text-[#38BDF8] font-medium">
              <Layers className="w-3.5 h-3.5" />
              FinTech Fraud &amp; Financial Crime Investigation Workspace
            </div>

            <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold tracking-tight text-white leading-[1.15]">
              Detect the Signal. Connect the Evidence. Stop Financial Fraud.
            </h1>

            <p className="text-base sm:text-lg text-slate-300 leading-relaxed max-w-2xl">
              An explainable financial crime investigation platform that links suspicious UPI
              transfers, account access anomalies, and money mule transfer graphs into triage-ready
              cases.
            </p>

            <div className="flex flex-wrap items-center gap-4 pt-2">
              <Link
                to={user ? "/app/overview" : "/login"}
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg bg-[#38BDF8] hover:bg-sky-400 text-[#0B1220] font-semibold text-sm transition-colors"
              >
                Launch Investigation Console
                <ArrowRight className="w-4 h-4" />
              </Link>
              <a
                href="#modules"
                className="inline-flex items-center gap-2 px-5 py-3 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-slate-200 font-medium text-sm transition-colors"
              >
                Explore Detection Modules
              </a>
            </div>
          </div>

          {/* 3-Step Workflow Card */}
          <div id="workflow" className="lg:col-span-5 panel-surface p-6 space-y-4">
            <div className="text-xs uppercase tracking-wider text-[#38BDF8] font-semibold">
              3-Step Investigation Pipeline
            </div>
            {[
              {
                step: "Step 1 — Ingest or Import Telemetry",
                desc: "Stream real-time UPI transfers or bulk-upload CSV datasets (up to 100k rows) with cross-bank external stub resolution.",
              },
              {
                step: "Step 2 — Score Across Three Engines",
                desc: "Evaluate sender baselines + Isolation Forest anomalies, bounded graph cycle/hop detection, and travel/device ATO heuristics.",
              },
              {
                step: "Step 3 — Correlate & Triage Cases",
                desc: "Route SLA-tracked alerts, inspect Account 360 timelines, and export audit-ready PDF dossiers.",
              },
            ].map((item) => (
              <div key={item.step} className="panel-subtle p-4 space-y-1">
                <div className="text-xs font-semibold text-white">{item.step}</div>
                <div className="text-xs text-slate-400 leading-relaxed">{item.desc}</div>
              </div>
            ))}
          </div>
        </section>

        {/* Three Core Modules */}
        <section id="modules" className="border-t border-slate-800/80 bg-[#101827]/50 py-16">
          <div className="max-w-7xl mx-auto px-6 space-y-8">
            <div className="max-w-2xl">
              <div className="text-xs uppercase tracking-wider text-[#38BDF8] font-semibold">
                Core Architecture
              </div>
              <h2 className="text-2xl sm:text-3xl font-bold text-white mt-2">
                Three Detection Engines. One Investigative Workspace.
              </h2>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <div className="panel-surface p-6 space-y-3">
                <div className="w-10 h-10 rounded-lg bg-sky-500/10 border border-sky-500/30 flex items-center justify-center">
                  <Activity className="w-5 h-5 text-sky-400" />
                </div>
                <h3 className="text-lg font-semibold text-white">
                  1. AI-Powered UPI Fraud Detection
                </h3>
                <p className="text-sm text-slate-400 leading-relaxed">
                  Splits sender baseline deviations and counterparty signals, pairing statistical
                  velocity rules with a persisted Isolation Forest model.
                </p>
              </div>

              <div className="panel-surface p-6 space-y-3">
                <div className="w-10 h-10 rounded-lg bg-amber-500/10 border border-amber-500/30 flex items-center justify-center">
                  <GitFork className="w-5 h-5 text-amber-400" />
                </div>
                <h3 className="text-lg font-semibold text-white">
                  2. Money Mule Network Detection
                </h3>
                <p className="text-sm text-slate-400 leading-relaxed">
                  Maps directed transfer graphs with bounded cycle checks, rapid pass-through
                  timing, and cross-bank stub visibility scoring.
                </p>
              </div>

              <div className="panel-surface p-6 space-y-3">
                <div className="w-10 h-10 rounded-lg bg-orange-500/10 border border-orange-500/30 flex items-center justify-center">
                  <UserCheck className="w-5 h-5 text-orange-400" />
                </div>
                <h3 className="text-lg font-semibold text-white">
                  3. Intelligent Account Takeover Detection
                </h3>
                <p className="text-sm text-slate-400 leading-relaxed">
                  Flags unrecognized devices, failed-login bursts, improbable travel speeds, and
                  high-value post-login outbound transfers.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Honest Telemetry Disclosure */}
        <section id="data-honesty" className="border-t border-slate-800/80 py-14">
          <div className="max-w-7xl mx-auto px-6">
            <div className="panel-surface p-6 sm:p-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
              <div className="space-y-2 max-w-3xl">
                <div className="inline-flex items-center gap-2 text-xs font-semibold text-emerald-300 uppercase tracking-wider">
                  <Database className="w-4 h-4" />
                  Simulated Data &amp; Bring-Your-Own-CSV Mode
                </div>
                <h3 className="text-lg font-bold text-white">
                  Transparent Telemetry Provenance — Zero Fabricated Benchmarks
                </h3>
                <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                  Out of the box, FinShield AI seeds deterministic simulated accounts and
                  transactions so analysts can explore cross-module fraud scenarios safely. Upload
                  your own CSV ledgers in the Import workspace to evaluate external bank transfers
                  alongside local accounts, with confidence notes reflecting actual data coverage.
                </p>
                <div className="flex flex-wrap gap-4 pt-1 text-xs text-slate-400">
                  <span className="flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                    No hardcoded production credentials
                  </span>
                  <span className="flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-400" />
                    Role-based permissions &amp; audit logging
                  </span>
                </div>
              </div>
              <Link
                to={user ? "/app/overview" : "/login"}
                className="shrink-0 inline-flex items-center gap-2 px-5 py-3 rounded-lg bg-[#38BDF8] hover:bg-sky-400 text-[#0B1220] font-semibold text-sm transition-colors"
              >
                {user ? "Open Console" : "Sign In"}
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
};
