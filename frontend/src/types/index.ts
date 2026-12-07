export type RiskLevel = "Low" | "Medium" | "High" | "Critical";
export type InvestigationStatus =
  "New" | "Under Review" | "Escalated" | "Resolved" | "False Positive";

export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: "admin" | "analyst" | "investigator";
  is_active: boolean;
}

export interface ContributingFactor {
  factor: string;
  value: string;
  weight: number;
  category?: string;
}

export interface Explanation {
  summary: string;
  observed_facts: string[];
  anomalies_detected: string[];
  inferences: string[];
  contributing_factors: ContributingFactor[];
  recommended_actions: string[];
  uncertainty_notes?: string[];
  disclaimer?: string;
  features?: Record<string, number>;
  rule_score?: number;
  ml_anomaly_score?: number;
  sender_signals?: {
    visibility: string;
    available: boolean;
    score: number;
    factors: ContributingFactor[];
  };
  counterparty_signals?: {
    visibility: string;
    available: boolean;
    score: number;
    factors: ContributingFactor[];
  };
  metrics?: Record<string, unknown>;
}

export interface DashboardOverview {
  data_source_note: string;
  data_coverage?: {
    full_visibility_tx_count: number;
    total_transactions: number;
    full_visibility_tx_pct: number;
    external_stub_accounts: number;
    simulated_tx_count: number;
    imported_tx_count: number;
    note: string;
  };
  metrics: {
    total_transactions: number;
    total_transaction_value: number;
    suspicious_transactions: number;
    accounts_under_investigation: number;
    total_accounts: number;
    suspicious_network_clusters: number;
    account_takeover_alerts: number;
    active_investigations: number;
    cross_module_incidents: number;
  };
  risk_distribution: { level: RiskLevel; count: number }[];
  activity_trend: {
    date: string;
    total_count: number;
    flagged_count: number;
    total_amount: number;
    flagged_amount: number;
  }[];
  network_summary: {
    id: string;
    cluster_name: string;
    network_risk_score: number;
    risk_level: RiskLevel;
    account_count: number;
    patterns: string[];
  }[];
  cross_module_summary: {
    id: string;
    incident_title: string;
    primary_account_id: string;
    modules_involved: string[];
    overall_risk_score: number;
    risk_level: RiskLevel;
    correlation_score: number;
    status: InvestigationStatus;
  }[];
  recent_alerts: {
    id: string;
    module: string;
    account_id: string;
    title: string;
    severity: RiskLevel;
    risk_score: number;
    confidence: number;
    status: string;
    detected_at: string;
    investigation_id: string | null;
  }[];
}

export interface TransactionItem {
  id: string;
  sender_account_id: string;
  receiver_account_id: string;
  amount: number;
  currency: string;
  timestamp: string;
  tx_type: string;
  status: string;
  channel: string;
  location: string;
  risk_score: number;
  risk_level: RiskLevel;
  confidence: number;
  ml_anomaly_score: number;
  rule_score: number;
  is_flagged: boolean;
  data_source?: string;
  is_simulated: boolean;
}

export interface TransactionDetailResponse {
  transaction: TransactionItem & {
    device_fingerprint: string | null;
    notes: string | null;
    explanation: Explanation;
  };
  sender: {
    id: string;
    holder_name: string;
    upi_id: string;
    home_location: string;
    avg_monthly_tx_amount: number;
    risk_score: number;
    risk_level: RiskLevel;
  } | null;
  receiver: {
    id: string;
    holder_name: string;
    upi_id: string;
    home_location: string;
    status: string;
    risk_score: number;
    risk_level: RiskLevel;
  } | null;
  related_alerts: {
    id: string;
    module: string;
    account_id: string;
    title: string;
    severity: RiskLevel;
    status: string;
    detected_at: string;
  }[];
  timeline: {
    timestamp: string;
    tx_id: string;
    summary: string;
    is_current: boolean;
    is_flagged: boolean;
  }[];
}

export interface GraphNode {
  id: string;
  holder_name: string;
  upi_id: string;
  account_type: string;
  status: string;
  home_location: string;
  visibility?: "full" | "partial" | "external_stub";
  bank_code?: string | null;
  data_source?: string;
  risk_score: number;
  risk_level: RiskLevel;
  cluster_id: string | null;
  in_degree: number;
  out_degree: number;
  degree_centrality: number;
  betweenness_centrality: number;
  total_in: number;
  total_out: number;
  rapid_forward_count: number;
  min_hop_delay_minutes: number | null;
  cycle_count: number;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  tx_count: number;
  total_amount: number;
  avg_amount: number;
  min_hop_delay_minutes: number | null;
  relationship_risk_score: number;
  pattern_tags: string[];
}

export interface MuleCluster {
  id: string;
  cluster_name: string;
  network_risk_score: number;
  risk_level: RiskLevel;
  account_ids: string[];
  patterns: string[];
  coverage?: number;
  explanation: Explanation;
}

export interface LoginEventItem {
  id: string;
  account_id: string;
  timestamp: string;
  device_fingerprint: string;
  device_name: string;
  browser: string;
  ip_address: string;
  approx_location: string;
  login_status: string;
  auth_method: string;
  risk_score: number;
  risk_level: RiskLevel;
  confidence: number;
  is_suspicious: boolean;
  is_known_device: boolean;
  explanation: Explanation;
}

export interface InvestigationSummary {
  id: string;
  incident_title: string;
  primary_account_id: string;
  related_account_ids: string[];
  modules_involved: string[];
  overall_risk_score: number;
  risk_level: RiskLevel;
  confidence: number;
  correlation_score: number;
  status: InvestigationStatus;
  decision_summary: string | null;
  summary_text: string;
  scenario_tag: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvestigationDetail extends InvestigationSummary {
  explanation: Explanation;
  timeline: {
    timestamp: string;
    module: string;
    event_type: string;
    reference_id: string;
    account_id: string;
    summary: string;
  }[];
  recommended_steps: string[];
  accounts: {
    id: string;
    holder_name: string;
    upi_id: string;
    account_type: string;
    home_location: string;
    status: string;
    risk_score: number;
    risk_level: RiskLevel;
  }[];
  evidences: {
    id: number;
    module: string;
    evidence_type: string;
    reference_id: string;
    description: string;
    severity: RiskLevel;
    signal_weight: number;
    reliability_score: number;
  }[];
  transactions: {
    id: string;
    sender_account_id: string;
    receiver_account_id: string;
    amount: number;
    timestamp: string;
    tx_type: string;
    status: string;
    risk_score: number;
    risk_level: RiskLevel;
    is_flagged: boolean;
  }[];
  login_events: {
    id: string;
    account_id: string;
    timestamp: string;
    device_name: string;
    browser: string;
    ip_address: string;
    approx_location: string;
    login_status: string;
    auth_method: string;
    risk_score: number;
    risk_level: RiskLevel;
  }[];
  clusters: {
    id: string;
    cluster_name: string;
    network_risk_score: number;
    risk_level: RiskLevel;
    account_ids: string[];
    patterns: string[];
  }[];
  notes: {
    id: number;
    author_name: string;
    note_text: string;
    decision_tag: string | null;
    created_at: string;
  }[];
}
