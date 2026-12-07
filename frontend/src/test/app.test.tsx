import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AlertQueuePage } from "../pages/AlertQueuePage";
import { ImportDataPage } from "../pages/ImportDataPage";
import { LandingPage } from "../pages/LandingPage";
import { LoginPage } from "../pages/LoginPage";
import { ExplanationPanel } from "../components/ExplanationPanel";
import { RiskBadge, StatusBadge } from "../components/RiskBadge";
import { AuthProvider, useAuth } from "../contexts/AuthContext";
import { DemoProvider } from "../contexts/DemoContext";
import { ToastProvider } from "../contexts/ToastContext";
import { apiRequest, setStoredToken } from "../services/api";

const SessionProbe: React.FC = () => {
  const { user, sessionExpired } = useAuth();
  if (!user && sessionExpired) {
    return <div>Redirected: session_expired</div>;
  }
  return (
    <div>
      <span>User:{user?.username ?? "none"}</span>
      <button
        type="button"
        onClick={() => {
          apiRequest("/api/dashboard/overview").catch(() => {});
        }}
      >
        Trigger401
      </button>
    </div>
  );
};

describe("FinShield AI Frontend Components & Flows", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    setStoredToken(null);
    vi.restoreAllMocks();
  });

  it("renders landing page hero, three core modules, and CTA", () => {
    render(
      <AuthProvider>
        <MemoryRouter>
          <LandingPage />
        </MemoryRouter>
      </AuthProvider>
    );

    expect(
      screen.getByText(/Detect the Signal\. Connect the Evidence\. Stop Financial Fraud\./i)
    ).toBeInTheDocument();
    expect(screen.getByText(/1\. AI-Powered UPI Fraud Detection/i)).toBeInTheDocument();
    expect(screen.getByText(/2\. Money Mule Network Detection/i)).toBeInTheDocument();
    expect(screen.getByText(/3\. Intelligent Account Takeover Detection/i)).toBeInTheDocument();
  });

  it("renders RiskBadge and StatusBadge with expected labels", () => {
    render(
      <div>
        <RiskBadge level="Critical" score={88.5} />
        <StatusBadge status="Escalated" />
      </div>
    );
    expect(screen.getByText(/Critical/i)).toBeInTheDocument();
    expect(screen.getByText("89")).toBeInTheDocument();
    expect(screen.getByText("Escalated")).toBeInTheDocument();
  });

  it("renders ExplanationPanel distinguishing facts, anomalies, inferences, and actions", () => {
    render(
      <ExplanationPanel
        explanation={{
          summary: "Flagged at High Risk.",
          observed_facts: ["Transaction TXN-1001 transferred INR 48,500."],
          anomalies_detected: ["Extreme Transaction Amount Deviation: 12.0x baseline"],
          inferences: ["Diverges sharply from historical baseline."],
          contributing_factors: [{ factor: "Amount Deviation", value: "12x", weight: 30 }],
          recommended_actions: ["Contact holder via verified channel."],
          uncertainty_notes: ["Simulated telemetry."],
        }}
      />
    );

    expect(screen.getByText(/Observed Facts/i)).toBeInTheDocument();
    expect(screen.getByText(/Algorithmically Detected Anomalies/i)).toBeInTheDocument();
    expect(screen.getByText(/Analytical Inferences/i)).toBeInTheDocument();
    expect(screen.getByText(/Recommended Investigator Actions/i)).toBeInTheDocument();
    expect(screen.getByText(/\+30/)).toBeInTheDocument();
  });

  it("renders LoginPage with empty defaults (no prefilled credentials) and submits login API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          access_token: "test-jwt",
          token_type: "bearer",
          user: {
            id: 2,
            username: "analyst",
            email: "analyst@finshield.ai",
            full_name: "Meera Nair (Fraud Analyst)",
            role: "analyst",
            is_active: true,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <AuthProvider>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </AuthProvider>
    );

    const userInput = screen.getByLabelText(/Username/i) as HTMLInputElement;
    const passInput = screen.getByLabelText(/Password/i) as HTMLInputElement;
    expect(userInput.value).toBe("");
    expect(passInput.value).toBe("");

    fireEvent.change(userInput, { target: { value: "analyst" } });
    fireEvent.change(passInput, { target: { value: "SomeSecret123!" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/auth/login",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("clears auth state and sets sessionExpired on mid-session 401", async () => {
    setStoredToken("valid-jwt");
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: 1,
            username: "admin",
            email: "admin@finshield.ai",
            full_name: "Admin",
            role: "admin",
            is_active: true,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Token expired" }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        })
      );

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/app"]}>
          <Routes>
            <Route path="/app" element={<SessionProbe />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => expect(screen.getByText("User:admin")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Trigger401"));
    await waitFor(() =>
      expect(screen.getByText("Redirected: session_expired")).toBeInTheDocument()
    );
  });

  it("supports Import Data CSV selection, dry-run validation, and per-row error preview", async () => {
    setStoredToken("valid-jwt");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url =
        typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
      if (url.includes("/api/auth/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: 1,
              username: "admin",
              email: "admin@finshield.ai",
              full_name: "Admin",
              role: "admin",
              is_active: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            dry_run: true,
            dataset: "transactions",
            data_source: "partner_bank_csv",
            total_rows: 3,
            valid_rows: 2,
            imported_rows: 0,
            stubs_created: 1,
            error_count: 1,
            errors: [{ row_number: 3, error: "amount must be positive", raw: { amount: "-50" } }],
            preview: [
              { sender_account_id: "ACC-1001", receiver_account_id: "new@okicici", amount: 1500 },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <DemoProvider>
            <MemoryRouter>
              <ImportDataPage />
            </MemoryRouter>
          </DemoProvider>
        </AuthProvider>
      </QueryClientProvider>
    );

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const csvFile = new File(
      ["sender_account_id,receiver_account_id,amount\nACC-1001,new@okicici,1500"],
      "tx.csv",
      {
        type: "text/csv",
      }
    );
    fireEvent.change(fileInput, { target: { files: [csvFile] } });
    fireEvent.click(screen.getByRole("button", { name: /Validate \(Dry Run\)/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/api/import/transactions?dry_run=true"),
        expect.objectContaining({ method: "POST" })
      );
      expect(screen.getByText(/amount must be positive/i)).toBeInTheDocument();
    });
  });

  it("renders Alert Queue KPIs and triggers assignee update & bulk status actions", async () => {
    setStoredToken("valid-jwt");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url =
        typeof input === "string" ? input : input instanceof Request ? input.url : input.toString();
      if (url.includes("/api/auth/me")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: 1,
              username: "investigator",
              email: "inv@finshield.ai",
              full_name: "Lead Investigator",
              role: "investigator",
              is_active: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/api/alerts/assignees")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: 1,
                  username: "investigator",
                  full_name: "Lead Investigator",
                  role: "investigator",
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/api/alerts/ALT-1001/assign")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ id: "ALT-1001", status: "Under Review", assigned_to_id: 1 }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.includes("/api/alerts/bulk-status")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ updated_count: 1, status: "Escalated", updated_ids: ["ALT-1001"] }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            kpis: { open_count: 4, overdue_count: 1, critical_open: 2, assigned_to_me: 1 },
            pagination: { page: 1, page_size: 20, total: 1, total_pages: 1 },
            items: [
              {
                id: "ALT-1001",
                module: "upi_fraud",
                account_id: "ACC-1024",
                title: "High-value anomaly burst",
                severity: "Critical",
                risk_score: 91.5,
                confidence: 0.9,
                status: "New",
                assigned_to_id: null,
                sla_due_at: new Date().toISOString(),
                sla_status: "overdue",
                detected_at: new Date().toISOString(),
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <AuthProvider>
            <DemoProvider>
              <MemoryRouter>
                <AlertQueuePage />
              </MemoryRouter>
            </DemoProvider>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>
    );

    await waitFor(() => expect(screen.getByText("ALT-1001")).toBeInTheDocument());
    expect(screen.getByText(/SLA Overdue/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Assign ALT-1001/i), { target: { value: "1" } });
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/alerts/ALT-1001/assign",
        expect.objectContaining({ method: "PATCH" })
      )
    );

    fireEvent.click(screen.getByLabelText(/Select alert ALT-1001/i));
    fireEvent.click(screen.getByRole("button", { name: /^Escalate$/i }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/alerts/bulk-status",
        expect.objectContaining({ method: "POST" })
      )
    );
  });
});
