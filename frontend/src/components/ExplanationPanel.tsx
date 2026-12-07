import React from "react";
import { AlertCircle, CheckCircle2, HelpCircle, Info, ShieldAlert } from "lucide-react";
import type { Explanation } from "../types";

export const ExplanationPanel: React.FC<{ explanation?: Explanation | null; title?: string }> = ({
  explanation,
  title = "Explainable AI & Evidence Assessment",
}) => {
  if (!explanation) return null;

  return (
    <div className="panel-subtle p-4 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h4 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-[#38BDF8]" />
            {title}
          </h4>
          {explanation.summary && (
            <p className="text-xs text-slate-300 mt-1 leading-relaxed">{explanation.summary}</p>
          )}
        </div>
      </div>

      {explanation.contributing_factors && explanation.contributing_factors.length > 0 && (
        <div>
          <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold mb-2">
            Contributing Risk Indicators
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {explanation.contributing_factors.map((f, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between gap-2 px-3 py-2 rounded-md bg-[#172235] border border-slate-700/60"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-slate-100 truncate">{f.factor}</div>
                  <div className="text-[11px] text-slate-400 truncate">{f.value}</div>
                </div>
                <span className="font-mono text-xs font-semibold text-[#38BDF8] shrink-0">
                  +{f.weight}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        {explanation.observed_facts?.length > 0 && (
          <div className="p-3 rounded-md bg-[#0B1220]/70 border border-slate-800 space-y-1.5">
            <div className="font-semibold text-slate-200 flex items-center gap-1.5">
              <Info className="w-3.5 h-3.5 text-sky-400" />
              Observed Facts
            </div>
            <ul className="space-y-1 text-slate-400">
              {explanation.observed_facts.map((item, i) => (
                <li key={i} className="leading-relaxed">
                  • {item}
                </li>
              ))}
            </ul>
          </div>
        )}

        {explanation.anomalies_detected?.length > 0 && (
          <div className="p-3 rounded-md bg-[#0B1220]/70 border border-slate-800 space-y-1.5">
            <div className="font-semibold text-amber-300 flex items-center gap-1.5">
              <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
              Algorithmically Detected Anomalies
            </div>
            <ul className="space-y-1 text-slate-300">
              {explanation.anomalies_detected.map((item, i) => (
                <li key={i} className="leading-relaxed">
                  • {item}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        {explanation.inferences?.length > 0 && (
          <div className="p-3 rounded-md bg-violet-500/5 border border-violet-500/20 space-y-1.5">
            <div className="font-semibold text-violet-300 flex items-center gap-1.5">
              <HelpCircle className="w-3.5 h-3.5 text-violet-400" />
              Analytical Inferences (Requires Verification)
            </div>
            <ul className="space-y-1 text-slate-300">
              {explanation.inferences.map((item, i) => (
                <li key={i} className="leading-relaxed">
                  • {item}
                </li>
              ))}
            </ul>
          </div>
        )}

        {explanation.recommended_actions?.length > 0 && (
          <div className="p-3 rounded-md bg-emerald-500/5 border border-emerald-500/20 space-y-1.5">
            <div className="font-semibold text-emerald-300 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
              Recommended Investigator Actions
            </div>
            <ul className="space-y-1 text-slate-300">
              {explanation.recommended_actions.map((item, i) => (
                <li key={i} className="leading-relaxed">
                  • {item}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {explanation.uncertainty_notes && explanation.uncertainty_notes.length > 0 && (
        <div className="text-[11px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 rounded-md px-3 py-2">
          <span className="font-semibold">Confidence / Uncertainty Note: </span>
          {explanation.uncertainty_notes.join(" ")}
        </div>
      )}

      {explanation.disclaimer && (
        <div className="text-[11px] text-slate-500 italic">{explanation.disclaimer}</div>
      )}
    </div>
  );
};
