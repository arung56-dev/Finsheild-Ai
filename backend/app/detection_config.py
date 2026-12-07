from functools import lru_cache

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class RiskTierThresholds(BaseModel):
    medium_min: float = 30.0
    high_min: float = 55.0
    critical_min: float = 75.0


class UpiDetectionThresholds(BaseModel):
    rule_weight: float = 0.68
    ml_weight: float = 0.32
    extreme_amount_zscore: float = 3.0
    extreme_amount_ratio: float = 5.0
    elevated_amount_zscore: float = 1.8
    elevated_amount_ratio: float = 2.8
    burst_1h_count: int = 3
    elevated_24h_count: int = 6
    behavioral_shift_ratio: float = 3.0
    receiver_low_history_count: int = 2
    flagged_threshold: float = 55.0
    iforest_contamination: float = 0.06
    iforest_estimators: int = 120
    min_ml_samples: int = 20
    duplicate_window_seconds: float = 5.0
    max_ingest_amount: float = 10_000_000.0


class MuleNetworkThresholds(BaseModel):
    rapid_hop_window_minutes: float = 90.0
    rapid_hop_min_amount: float = 5000.0
    rapid_hop_min_ratio: float = 0.40
    rapid_hop_max_ratio: float = 1.25
    fan_in_min_degree: int = 3
    fan_out_min_degree: int = 3
    min_passthrough_ratio: float = 0.45
    high_betweenness_threshold: float = 0.04
    max_cycle_length: int = 5
    cycle_max_count: int = 500
    cycle_time_budget_seconds: float = 2.0
    cluster_min_nodes: int = 3
    cluster_min_risk: float = 40.0
    incremental_hops: int = 2
    incremental_days: int = 7


class AtoDetectionThresholds(BaseModel):
    suspicious_threshold: float = 50.0
    improbable_travel_min_km: float = 350.0
    improbable_travel_min_speed_kmh: float = 650.0
    unusual_home_distance_km: float = 300.0
    failed_burst_count: int = 3
    failed_window_seconds: int = 3600
    multi_device_window_seconds: int = 7200
    post_login_tx_window_seconds: int = 7200


class CorrelationThresholds(BaseModel):
    login_episode_gap_hours: int = 6
    ato_to_upi_window_hours: int = 6
    downstream_cluster_window_hours: int = 12
    upi_burst_window_hours: int = 24
    synergy_bonus_cap: float = 24.0
    single_module_risk_cap: float = 74.0
    single_module_extreme_override: float = 88.0


class ImportLimits(BaseModel):
    max_csv_bytes: int = 10 * 1024 * 1024
    max_csv_rows: int = 100_000
    preview_rows: int = 20


class DetectionConfig(BaseSettings):
    risk_tiers: RiskTierThresholds = Field(default_factory=RiskTierThresholds)
    upi: UpiDetectionThresholds = Field(default_factory=UpiDetectionThresholds)
    mule: MuleNetworkThresholds = Field(default_factory=MuleNetworkThresholds)
    ato: AtoDetectionThresholds = Field(default_factory=AtoDetectionThresholds)
    correlation: CorrelationThresholds = Field(default_factory=CorrelationThresholds)
    imports: ImportLimits = Field(default_factory=ImportLimits)
    ml_train_normal_only: bool = True

    model_config = SettingsConfigDict(
        env_prefix="FINSHIELD_CFG_",
        env_nested_delimiter="__",
        extra="ignore",
    )


@lru_cache
def get_detection_config() -> DetectionConfig:
    return DetectionConfig()
