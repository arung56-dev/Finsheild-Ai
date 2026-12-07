import React from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, message: error?.message || "Unexpected rendering error" };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#0B1220] text-[#F8FAFC] flex items-center justify-center p-6">
          <div className="panel-surface max-w-md w-full p-6 space-y-4 text-center">
            <div className="w-11 h-11 rounded-xl bg-red-500/15 border border-red-500/30 flex items-center justify-center mx-auto">
              <AlertTriangle className="w-5 h-5 text-red-400" />
            </div>
            <h2 className="text-lg font-bold text-white">Something went wrong in the console</h2>
            <p className="text-xs text-slate-400 break-words">{this.state.message}</p>
            <button
              type="button"
              onClick={() => {
                this.setState({ hasError: false, message: "" });
                window.location.href = "/app/overview";
              }}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#38BDF8] text-[#0B1220] font-semibold text-xs"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reload Overview
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
