import React from "react";

export const CardGridSkeleton: React.FC<{ count?: number }> = ({ count = 4 }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 animate-pulse">
    {Array.from({ length: count }).map((_, idx) => (
      <div key={idx} className="panel-surface p-4 space-y-3">
        <div className="h-3 w-24 rounded bg-slate-700/60" />
        <div className="h-7 w-20 rounded bg-slate-700/80" />
        <div className="h-2.5 w-32 rounded bg-slate-800/80" />
      </div>
    ))}
  </div>
);

export const TableSkeleton: React.FC<{ rows?: number; cols?: number }> = ({
  rows = 6,
  cols = 5,
}) => (
  <div className="panel-surface p-4 space-y-3 animate-pulse">
    <div className="h-4 w-48 rounded bg-slate-700/60" />
    <div className="space-y-2.5 pt-2">
      {Array.from({ length: rows }).map((_, r) => (
        <div
          key={r}
          className="grid gap-3"
          style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}
        >
          {Array.from({ length: cols }).map((__, c) => (
            <div key={c} className="h-4 rounded bg-slate-800/90" />
          ))}
        </div>
      ))}
    </div>
  </div>
);
