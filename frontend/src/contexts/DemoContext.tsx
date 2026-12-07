import React, { createContext, useCallback, useContext, useState } from "react";
import { apiRequest } from "../services/api";

interface DemoContextValue {
  refreshTick: number;
  busyAction: string | null;
  statusBanner: { type: "success" | "error"; message: string } | null;
  clearBanner: () => void;
  triggerRefresh: () => void;
  loadScenario: (scenario: "scenario_a" | "scenario_b" | "scenario_c") => Promise<void>;
  runAllDetectors: () => Promise<void>;
  resetDemo: () => Promise<void>;
}

const DemoContext = createContext<DemoContextValue | undefined>(undefined);

export const DemoProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [refreshTick, setRefreshTick] = useState(0);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);

  const triggerRefresh = useCallback(() => setRefreshTick((t) => t + 1), []);
  const clearBanner = useCallback(() => setStatusBanner(null), []);

  const loadScenario = useCallback(async (scenario: "scenario_a" | "scenario_b" | "scenario_c") => {
    setBusyAction(scenario);
    setStatusBanner(null);
    try {
      const res = await apiRequest<{ title: string; description: string }>("/api/demo/scenario", {
        method: "POST",
        body: JSON.stringify({ scenario }),
      });
      setStatusBanner({ type: "success", message: `${res.title} — ${res.description}` });
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setStatusBanner({
        type: "error",
        message: err instanceof Error ? err.message : "Failed to load scenario",
      });
    } finally {
      setBusyAction(null);
    }
  }, []);

  const runAllDetectors = useCallback(async () => {
    setBusyAction("run_all");
    setStatusBanner(null);
    try {
      const res = await apiRequest<{
        upi_fraud: { flagged: number };
        money_mule: { clusters_detected: number };
        account_takeover: { suspicious: number };
        cross_module_correlation: { cross_module_incidents: number };
      }>("/api/demo/run-all", { method: "POST" });
      setStatusBanner({
        type: "success",
        message: `Detection pipeline completed: ${res.upi_fraud.flagged} flagged UPI txns, ${res.money_mule.clusters_detected} mule cluster(s), ${res.account_takeover.suspicious} ATO alerts, ${res.cross_module_correlation.cross_module_incidents} cross-module incident(s).`,
      });
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setStatusBanner({
        type: "error",
        message: err instanceof Error ? err.message : "Detection run failed",
      });
    } finally {
      setBusyAction(null);
    }
  }, []);

  const resetDemo = useCallback(async () => {
    setBusyAction("reset");
    setStatusBanner(null);
    try {
      const res = await apiRequest<{ accounts: number; transactions: number }>("/api/demo/reset", {
        method: "POST",
        body: JSON.stringify({ confirm: "RESET" }),
      });
      setStatusBanner({
        type: "success",
        message: `Demo environment reset to baseline (${res.accounts} accounts, ${res.transactions} simulated transactions).`,
      });
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setStatusBanner({
        type: "error",
        message: err instanceof Error ? err.message : "Reset failed",
      });
    } finally {
      setBusyAction(null);
    }
  }, []);

  return (
    <DemoContext.Provider
      value={{
        refreshTick,
        busyAction,
        statusBanner,
        clearBanner,
        triggerRefresh,
        loadScenario,
        runAllDetectors,
        resetDemo,
      }}
    >
      {children}
    </DemoContext.Provider>
  );
};

export function useDemo(): DemoContextValue {
  const ctx = useContext(DemoContext);
  if (!ctx) throw new Error("useDemo must be used within DemoProvider");
  return ctx;
}
