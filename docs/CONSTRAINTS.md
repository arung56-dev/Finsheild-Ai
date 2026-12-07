# FinShield AI — Detection Thresholds, Limits & Validation Constraints

Every value below reflects the live defaults enforced by [`backend/app/detection_config.py`](../backend/app/detection_config.py), [`backend/app/utils/rate_limit.py`](../backend/app/utils/rate_limit.py), [`backend/app/services/import_service.py`](../backend/app/services/import_service.py), [`backend/app/api/alerts.py`](../backend/app/api/alerts.py), and [`backend/app/schemas/common.py`](../backend/app/schemas/common.py). Runtime detection settings can be inspected at `GET /api/settings/constraints` and overridden via `FINSHIELD_CFG_*` environment variables.

## 1. Risk Tiers (`RiskTierConfig`)

| Tier | Condition |
|---|---|
| Critical | `score >= 75.0` (`critical_min`) |
| High | `55.0 <= score < 75.0` (`high_min`) |
| Medium | `30.0 <= score < 55.0` (`medium_min`) |
| Low | `score < 30.0` |

Scores are clamped to `[0.0, 100.0]`.

## 2. UPI Transaction Fraud Detection (`UPIDetectionConfig`)

| Parameter | Value | Description |
|---|---|---|
| `rule_weight` | `0.68` | Hybrid score weight assigned to rule/statistical signals |
| `ml_weight` | `0.32` | Hybrid score weight assigned to IsolationForest anomaly score |
| `extreme_amount_zscore` | `3.0` | Robust MAD/std z-score triggering extreme deviation signal |
| `extreme_amount_ratio` | `5.0` | Amount / sender baseline ratio triggering extreme deviation |
| `elevated_amount_zscore` | `1.8` | Elevated deviation z-score threshold |
| `elevated_amount_ratio` | `2.8` | Elevated amount / baseline ratio threshold |
| `burst_1h_count` | `3` | Prior transactions within 1 hour marking a velocity burst |
| `elevated_24h_count` | `6` | Prior transactions within 24 hours marking elevated activity |
| `behavioral_shift_ratio` | `3.0` | Recent-vs-historical spend jump ratio |
| `receiver_low_history_count` | `2` | Counterparty prior receipt count below which low-history note applies |
| `flagged_threshold` | `55.0` | Combined risk score threshold flagging a transaction |
| `iforest_contamination` | `0.06` | `IsolationForest` contamination parameter |
| `iforest_estimators` | `120` | Number of trees (`n_estimators`) in `IsolationForest` |
| `min_ml_samples` | `20` | Minimum sample vectors required before fitting `IsolationForest` |
| `duplicate_window_seconds` | `5.0` | Rapid duplicate burst check window on single ingest |
| `max_ingest_amount` | `10,000,000.0` | Maximum allowed INR amount on `POST /api/upi/transactions` (`gt=0, le=10_000_000`) |

### Cross-Bank Stub Scoring Behavior
- Unknown sender/receiver identifiers in `POST /api/upi/transactions` and bulk CSV import automatically create an `external_stub` account (`visibility="external_stub"`).
- Scoring returns split `sender_signals` and `counterparty_signals`.
- When counterparty visibility is `external_stub`, missing counterparty network history does **not** add false risk penalties; instead confidence is reduced and `"Counterparty is at another institution; network signals unavailable."` is recorded in `uncertainty_notes`.

## 3. Money Mule Network Detection (`MuleDetectionConfig`)

| Parameter | Value | Description |
|---|---|---|
| `rapid_hop_window_minutes` | `90.0` | Max elapsed minutes between inbound receipt and outbound forward hop |
| `rapid_hop_min_amount` | `5000.0` | Minimum INR transfer amount eligible for rapid-hop pass-through detection |
| `rapid_hop_min_ratio` | `0.40` | Minimum outbound/inbound pass-through amount ratio |
| `rapid_hop_max_ratio` | `1.25` | Maximum outbound/inbound pass-through amount ratio |
| `fan_in_min_degree` | `3` | Distinct inbound senders required for fan-in concentration signal |
| `fan_out_min_degree` | `3` | Distinct outbound receivers required for fan-out layering signal |
| `min_passthrough_ratio` | `0.45` | Minimum total outbound/inbound volume ratio for pass-through node scoring |
| `high_betweenness_threshold` | `0.04` | Graph betweenness centrality threshold for bridge-node flagging |
| `max_cycle_length` | `5` | Maximum directed cycle hop length inspected (`2..5`) |
| `cycle_max_count` | `500` | Upper bound on enumerated cycles before stopping safely |
| `cycle_time_budget_seconds` | `2.0` | Wall-clock time budget for cycle enumeration (`truncated=True` + warning if hit) |
| `cluster_min_nodes` | `3` | Minimum nodes required to persist a `MuleCluster` |
| `cluster_min_risk` | `40.0` | Minimum cluster network risk score to persist |
| `incremental_hops` | `2` | Neighborhood hop radius scanned on single flagged transaction ingest |
| `incremental_days` | `7` | Lookback days scanned during `analyze_neighborhood` |

- Nodes with `visibility == "external_stub"` receive network risk `0.0` and do not inflate bridge centrality. Each cluster reports `coverage = observed_edges / total_edges`.

## 4. Account Takeover Detection (`ATODetectionConfig`)

| Parameter | Value | Description |
|---|---|---|
| `suspicious_threshold` | `50.0` | Score threshold marking a `LoginEvent` suspicious |
| `improbable_travel_min_km` | `350.0` | Minimum Haversine distance (km) from prior login for impossible travel check |
| `improbable_travel_min_speed_kmh` | `650.0` | Implied travel velocity (km/h) threshold |
| `unusual_home_distance_km` | `300.0` | Distance from account `home_location` raising location anomaly signal |
| `failed_burst_count` | `3` | Prior failed attempts within window triggering brute-force signal |
| `failed_window_seconds` | `3600` | Lookback window (`60 min`) for failed login attempts |
| `multi_device_window_seconds` | `7200` | Window (`2 hours`) counting distinct login devices |
| `post_login_tx_window_seconds` | `7200` | Post-login window (`2 hours`) linking high-value transactions |

## 5. Cross-Module Correlation (`CorrelationConfig`)

| Parameter | Value | Description |
|---|---|---|
| `login_episode_gap_hours` | `6` | Max gap grouping suspicious logins into one ATO episode |
| `ato_to_upi_window_hours` | `6` | Post-ATO window linking flagged UPI transfers |
| `downstream_cluster_window_hours` | `12` | Post-episode window pulling downstream mule cluster hops |
| `upi_burst_window_hours` | `24` | Temporal clustering window for standalone UPI fraud incidents |
| `synergy_bonus_cap` | `24.0` | Maximum cross-module synergy bonus points |
| `single_module_risk_cap` | `74.0` | Maximum overall score for single-module incidents unless extreme override hits |
| `single_module_extreme_override` | `88.0` | Single-module peak required to exceed `single_module_risk_cap` |

## 6. Bulk CSV Import Limits (`ImportConfig`)

| Parameter | Value | Description |
|---|---|---|
| `max_csv_bytes` | `10,485,760` (`10 MB`) | Maximum uploaded CSV payload size |
| `max_csv_rows` | `100,000` | Maximum parsed data rows per import request |
| `preview_rows` | `20` | Number of parsed sample rows returned in response preview |

## 7. Security, Rate Limiting, Pagination & Alert SLA

- **Secret Key Policy (`config.py`)**: Required in non-development environments via `FINSHIELD_SECRET_KEY`; minimum length **32 characters**; legacy default rejected.
- **Login Rate Limiter (`utils/rate_limit.py`)**: `5` failed login attempts per `username + IP` within `900` seconds (`15 minutes`) returns HTTP `429`.
- **Token Revocation**: Every JWT includes a UUID4 `jti` claim checked against `token_blacklist` and revoked on `POST /api/auth/logout`.
- **RBAC Permissions**: Enforced via `roles.permissions_json`:
  - `analyst`: `read`, `analyze`, `investigate`, `notes`
  - `investigator`: `analyst` + `escalate`, `resolve`, `audit_logs`
  - `admin`: full permissions including `demo_control` and user management
- **Demo Reset Confirmation**: `POST /api/demo/reset` requires body `{"confirm": "RESET"}`, admin `demo_control` permission, and returns `403` when `ENVIRONMENT=production`.
- **API Pagination**: Transaction, Alert, and Account list endpoints enforce `page >= 1`, `5 <= page_size <= 100`.
- **Alert Queue SLA Deadlines (`api/alerts.py`)**: `Critical = 4h`, `High = 12h`, `Medium = 24h`, `Low = 48h` after `detected_at` (flagged `due_soon` within `2h` of deadline, `overdue` once past).
