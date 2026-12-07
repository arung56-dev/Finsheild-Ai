import { useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "../services/api";
import type { RiskLevel } from "../types";

export interface AlertQueueItem {
  id: string;
  module: string;
  account_id: string;
  transaction_id?: string | null;
  login_event_id?: string | null;
  cluster_id?: string | null;
  title: string;
  severity: RiskLevel;
  risk_score: number;
  confidence: number;
  status: string;
  assigned_to_id?: number | null;
  assignee_username?: string | null;
  assignee_full_name?: string | null;
  sla_due_at: string;
  sla_status: "overdue" | "due_soon" | "ok" | "closed";
  detected_at: string;
}

export interface AlertQueueResponse {
  kpis: {
    open_count: number;
    overdue_count: number;
    critical_open: number;
    assigned_to_me: number;
  };
  pagination: { page: number; page_size: number; total: number; total_pages: number };
  items: AlertQueueItem[];
}

export interface AssigneeUser {
  id: number;
  username: string;
  full_name: string;
  role: string;
}

export interface AccountListResponse {
  pagination: { page: number; page_size: number; total: number; total_pages: number };
  items: {
    id: string;
    holder_name: string;
    upi_id: string;
    account_type: string;
    home_location: string;
    risk_score: number;
    risk_level: RiskLevel;
    status: string;
    visibility: string;
    bank_code?: string | null;
    data_source: string;
    is_simulated: boolean;
  }[];
}

export interface Account360Response {
  account: {
    id: string;
    holder_name: string;
    upi_id: string;
    account_type: string;
    home_location: string;
    avg_monthly_tx_amount: number;
    avg_tx_frequency: number;
    usual_active_hours: string;
    risk_score: number;
    risk_level: RiskLevel;
    status: string;
    visibility: string;
    bank_code?: string | null;
    ifsc_prefix?: string | null;
    data_source: string;
    is_simulated: boolean;
    created_at: string;
  };
  devices: {
    id: number;
    device_fingerprint: string;
    device_name: string;
    os: string;
    browser: string;
    is_trusted: boolean;
    last_seen: string;
  }[];
  login_history: {
    id: string;
    timestamp: string;
    device_name: string;
    device_fingerprint: string;
    approx_location: string;
    login_status: string;
    risk_score: number;
    risk_level: RiskLevel;
    is_suspicious: boolean;
  }[];
  recent_transactions: {
    id: string;
    sender_account_id: string;
    receiver_account_id: string;
    direction: "inbound" | "outbound";
    amount: number;
    timestamp: string;
    tx_type: string;
    risk_score: number;
    risk_level: RiskLevel;
    is_flagged: boolean;
    data_source: string;
  }[];
  top_counterparties: {
    account_id: string;
    holder_name: string;
    visibility: string;
    bank_code?: string | null;
    sent_count: number;
    sent_amount: number;
    recv_count: number;
    recv_amount: number;
    total_volume: number;
  }[];
  alerts: {
    id: string;
    module: string;
    title: string;
    severity: RiskLevel;
    risk_score: number;
    status: string;
    detected_at: string;
  }[];
  investigations: {
    id: string;
    incident_title: string;
    overall_risk_score: number;
    risk_level: RiskLevel;
    status: string;
    modules_involved: string[];
  }[];
  clusters: {
    id: string;
    cluster_name: string;
    network_risk_score: number;
    risk_level: RiskLevel;
  }[];
  mini_graph: {
    nodes: {
      id: string;
      holder_name: string;
      account_type: string;
      visibility: string;
      risk_score: number;
      risk_level: RiskLevel;
      is_primary: boolean;
    }[];
    edges: {
      source: string;
      target: string;
      tx_count: number;
      total_amount: number;
      risk_score: number;
      tags: string[];
    }[];
  };
}

export interface ConstraintsPayload {
  environment: string;
  risk_tiers: Record<string, number>;
  upi: Record<string, number | boolean>;
  mule: Record<string, number>;
  ato: Record<string, number>;
  correlation: Record<string, number>;
  imports: Record<string, number>;
  model_info: Record<string, unknown>;
  alembic: { current_revision: string | null; head_revision: string | null; is_at_head: boolean };
}

export function useAlertQueue(params: URLSearchParams, refreshTick: number) {
  return useQuery<AlertQueueResponse>({
    queryKey: ["alerts", params.toString(), refreshTick],
    queryFn: () => apiRequest<AlertQueueResponse>(`/api/alerts?${params.toString()}`),
  });
}

export function useAlertAssignees() {
  return useQuery<{ items: AssigneeUser[] }>({
    queryKey: ["alert-assignees"],
    queryFn: () => apiRequest<{ items: AssigneeUser[] }>("/api/alerts/assignees"),
    staleTime: 60_000,
  });
}

export function useAccountsDirectory(params: URLSearchParams, refreshTick: number) {
  return useQuery<AccountListResponse>({
    queryKey: ["accounts-dir", params.toString(), refreshTick],
    queryFn: () => apiRequest<AccountListResponse>(`/api/accounts?${params.toString()}`),
  });
}

export function useAccount360(accountId: string | undefined, refreshTick: number) {
  return useQuery<Account360Response>({
    queryKey: ["account-360", accountId, refreshTick],
    queryFn: () => apiRequest<Account360Response>(`/api/accounts/${accountId}/360`),
    enabled: Boolean(accountId),
  });
}

export function useConstraintsInfo(refreshTick: number) {
  return useQuery<ConstraintsPayload>({
    queryKey: ["settings-constraints", refreshTick],
    queryFn: () => apiRequest<ConstraintsPayload>("/api/settings/constraints"),
  });
}

export function useInvalidateAlerts() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["alerts"] });
}
