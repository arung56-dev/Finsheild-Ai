import React from "react";
import type { RiskLevel } from "../types";

export const RISK_COLORS: Record<
  RiskLevel,
  { text: string; bg: string; border: string; hex: string }
> = {
  Low: {
    text: "text-emerald-400",
    bg: "bg-emerald-500/10",
    border: "border-emerald-500/30",
    hex: "#22C55E",
  },
  Medium: {
    text: "text-amber-400",
    bg: "bg-amber-500/10",
    border: "border-amber-500/30",
    hex: "#F59E0B",
  },
  High: {
    text: "text-orange-400",
    bg: "bg-orange-500/10",
    border: "border-orange-500/30",
    hex: "#F97316",
  },
  Critical: {
    text: "text-red-400",
    bg: "bg-red-500/10",
    border: "border-red-500/30",
    hex: "#EF4444",
  },
};

export const RiskBadge: React.FC<{ level: RiskLevel | string; score?: number }> = ({
  level,
  score,
}) => {
  const key = (["Low", "Medium", "High", "Critical"].includes(level) ? level : "Low") as RiskLevel;
  const style = RISK_COLORS[key];
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${style.bg} ${style.text} ${style.border}`}
    >
      <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: style.hex }} />
      {level}
      {typeof score === "number" && (
        <span className="font-mono opacity-90">{score.toFixed(0)}</span>
      )}
    </span>
  );
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const map: Record<string, string> = {
    New: "bg-sky-500/10 text-sky-400 border-sky-500/30",
    "Under Review": "bg-amber-500/10 text-amber-400 border-amber-500/30",
    Escalated: "bg-red-500/10 text-red-400 border-red-500/30",
    Resolved: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
    "False Positive": "bg-slate-500/10 text-slate-400 border-slate-500/30",
    flagged: "bg-red-500/10 text-red-400 border-red-500/30",
    completed: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
    failed: "bg-red-500/10 text-red-400 border-red-500/30",
    success: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
  };
  const cls = map[status] ?? "bg-slate-500/10 text-slate-300 border-slate-500/30";
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-md text-xs font-medium border ${cls}`}
    >
      {status}
    </span>
  );
};

export const ModuleBadge: React.FC<{ module: string }> = ({ module }) => {
  const labels: Record<string, { label: string; cls: string }> = {
    upi_fraud: { label: "UPI Fraud", cls: "bg-sky-500/10 text-sky-300 border-sky-500/25" },
    money_mule: {
      label: "Mule Network",
      cls: "bg-amber-500/10 text-amber-300 border-amber-500/25",
    },
    account_takeover: {
      label: "Account Takeover",
      cls: "bg-orange-500/10 text-orange-300 border-orange-500/25",
    },
    cross_module: {
      label: "Cross-Module",
      cls: "bg-violet-500/15 text-violet-300 border-violet-500/30",
    },
  };
  const info = labels[module] ?? {
    label: module,
    cls: "bg-slate-700/40 text-slate-300 border-slate-600",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${info.cls}`}
    >
      {info.label}
    </span>
  );
};
