import React, { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  BellRing,
  ChevronLeft,
  ChevronRight,
  FileSearch,
  FileSpreadsheet,
  GitFork,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Play,
  RotateCcw,
  Settings,
  Shield,
  ShieldAlert,
  Sun,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { useDemo } from "../contexts/DemoContext";
import { useTheme } from "../contexts/ThemeContext";

const NAV_ITEMS = [
  { to: "/app/overview", label: "Overview", icon: LayoutDashboard },
  { to: "/app/alerts", label: "Alert Queue", icon: BellRing },
  { to: "/app/accounts", label: "Accounts 360", icon: Users },
  { to: "/app/upi-fraud", label: "UPI Fraud Detection", icon: Activity },
  { to: "/app/money-mule", label: "Money Mule Network", icon: GitFork },
  { to: "/app/account-takeover", label: "Account Takeover", icon: UserCheck },
  { to: "/app/investigations", label: "Investigations", icon: FileSearch },
  { to: "/app/import", label: "Import Data", icon: FileSpreadsheet },
  { to: "/app/analytics", label: "Analytics & Reports", icon: BarChart3 },
  { to: "/app/settings", label: "Settings", icon: Settings },
];

export const AppShell: React.FC = () => {
  const { user, logout } = useAuth();
  const { busyAction, statusBanner, clearBanner, loadScenario, runAllDetectors, resetDemo } =
    useDemo();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [selectedScenario, setSelectedScenario] = useState<
    "scenario_a" | "scenario_b" | "scenario_c"
  >("scenario_c");

  const handleLogout = async () => {
    await logout();
    navigate("/");
  };

  return (
    <div className="min-h-screen bg-[#0B1220] text-[#F8FAFC] flex">
      {/* Mobile Sidebar Backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Left Sidebar */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-50 h-screen bg-[#101827] border-r border-slate-800/90 flex flex-col transition-all duration-200 ${
          collapsed ? "w-[72px]" : "w-64"
        } ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
      >
        <div className="h-16 px-4 flex items-center justify-between border-b border-slate-800/80">
          <button
            type="button"
            onClick={() => navigate("/")}
            className="flex items-center gap-2.5 text-left min-w-0"
          >
            <div className="w-8 h-8 rounded-lg bg-[#38BDF8]/15 border border-[#38BDF8]/40 flex items-center justify-center shrink-0">
              <Shield className="w-4 h-4 text-[#38BDF8]" />
            </div>
            {!collapsed && (
              <div className="truncate">
                <div className="text-sm font-bold tracking-tight text-white">FinShield AI</div>
                <div className="text-[10px] uppercase tracking-wider text-slate-400">
                  Fraud Intelligence
                </div>
              </div>
            )}
          </button>

          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className="hidden lg:flex p-1.5 rounded-md hover:bg-slate-800 text-slate-400"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={collapsed ? "Expand navigation sidebar" : "Collapse navigation sidebar"}
            aria-expanded={!collapsed}
          >
            {collapsed ? (
              <ChevronRight className="w-4 h-4" aria-hidden="true" />
            ) : (
              <ChevronLeft className="w-4 h-4" aria-hidden="true" />
            )}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation sidebar"
            className="lg:hidden p-1.5 rounded-md hover:bg-slate-800 text-slate-400"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <nav aria-label="Primary navigation" className="flex-1 p-3 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-[#38BDF8]/12 text-[#38BDF8] border border-[#38BDF8]/25"
                      : "text-slate-400 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent"
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800/80 space-y-2">
          {!collapsed && user && (
            <div className="px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-800">
              <div className="text-xs font-semibold text-slate-100 truncate">{user.full_name}</div>
              <div className="text-[11px] text-[#38BDF8] uppercase tracking-wider font-medium mt-0.5">
                {user.role}
              </div>
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            aria-label="Sign out of FinShield AI"
            className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition-colors"
          >
            <LogOut className="w-4 h-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Navigation + Judge Demo Control Bar */}
        <header className="sticky top-0 z-30 bg-[#101827]/95 backdrop-blur border-b border-slate-800/90 px-4 lg:px-6 py-2.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation menu"
                className="lg:hidden p-2 rounded-lg bg-[#172235] border border-slate-700 text-slate-300"
              >
                <Menu className="w-4 h-4" aria-hidden="true" />
              </button>
              <div className="hidden sm:flex items-center gap-2 px-2.5 py-1 rounded-md bg-violet-500/10 border border-violet-500/25 text-xs text-violet-300">
                <ShieldAlert className="w-3.5 h-3.5" />
                <span>Simulated Telemetry Environment</span>
              </div>
              <button
                type="button"
                aria-label="Toggle light or dark theme"
                onClick={toggleTheme}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#172235] border border-slate-700 text-xs text-slate-300 hover:text-white"
              >
                {theme === "dark" ? (
                  <Sun className="w-3.5 h-3.5 text-amber-300" />
                ) : (
                  <Moon className="w-3.5 h-3.5 text-sky-500" />
                )}
                <span className="hidden md:inline">{theme === "dark" ? "Light" : "Dark"}</span>
              </button>
            </div>

            {/* Interactive Demo Controls (Admin Only) */}
            {user?.role === "admin" && (
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Select demo scenario"
                  value={selectedScenario}
                  onChange={(e) =>
                    setSelectedScenario(
                      e.target.value as "scenario_a" | "scenario_b" | "scenario_c"
                    )
                  }
                  className="bg-[#172235] border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-[#38BDF8]"
                >
                  <option value="scenario_c">Scenario C: Connected ATO + UPI + Mule</option>
                  <option value="scenario_a">Scenario A: Suspicious UPI Burst</option>
                  <option value="scenario_b">Scenario B: Money Mule Network</option>
                </select>

                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => loadScenario(selectedScenario)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] font-semibold text-xs transition-colors"
                >
                  <Play className="w-3.5 h-3.5" />
                  {busyAction?.startsWith("scenario") ? "Loading..." : "Load Scenario"}
                </button>

                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={runAllDetectors}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] disabled:opacity-50 border border-slate-700 text-xs font-medium text-slate-200 transition-colors"
                >
                  {busyAction === "run_all" ? "Analyzing..." : "Run Correlation"}
                </button>

                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Reset demo database to baseline? All custom changes will be overwritten."
                      )
                    ) {
                      resetDemo();
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] disabled:opacity-50 border border-slate-700 text-xs text-slate-300 transition-colors"
                  title="Reset demo dataset to baseline"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span className="hidden md:inline">
                    {busyAction === "reset" ? "Resetting..." : "Reset Demo"}
                  </span>
                </button>
              </div>
            )}
          </div>

          {statusBanner && (
            <div
              className={`mt-2.5 px-3 py-2 rounded-lg text-xs flex items-center justify-between gap-2 border ${
                statusBanner.type === "success"
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-red-500/10 border-red-500/30 text-red-300"
              }`}
            >
              <span>{statusBanner.message}</span>
              <button type="button" onClick={clearBanner} className="opacity-75 hover:opacity-100">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
