from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(32), unique=True, nullable=False, index=True)  # admin, analyst, investigator
    description = Column(String(240), nullable=False)
    permissions_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    users = relationship("User", back_populates="role_obj")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(120), unique=True, nullable=False)
    full_name = Column(String(120), nullable=False)
    hashed_password = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="analyst")  # admin, analyst, investigator
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    role_obj = relationship("Role", back_populates="users")


class Account(Base):
    __tablename__ = "accounts"

    id = Column(String(32), primary_key=True, index=True)  # e.g., ACC-1024
    holder_name = Column(String(120), nullable=False)
    upi_id = Column(String(120), unique=True, nullable=False, index=True)
    account_type = Column(String(32), nullable=False, default="savings")  # savings, current, merchant
    home_location = Column(String(120), nullable=False, default="Mumbai, IN")
    home_lat = Column(Float, nullable=False, default=19.0760)
    home_lon = Column(Float, nullable=False, default=72.8777)
    avg_monthly_tx_amount = Column(Float, nullable=False, default=4500.0)
    avg_tx_frequency = Column(Float, nullable=False, default=3.0)
    usual_active_hours = Column(String(32), nullable=False, default="08-22")
    status = Column(String(32), nullable=False, default="active")  # active, dormant, under_review, escalated
    bank_code = Column(String(32), nullable=True, index=True)
    ifsc_prefix = Column(String(16), nullable=True)
    visibility = Column(
        String(24), nullable=False, default="full", index=True
    )  # full, partial, external_stub
    data_source = Column(String(64), nullable=False, default="simulated")
    risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(16), nullable=False, default="Low", index=True)
    is_simulated = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    devices = relationship("Device", back_populates="account", cascade="all, delete-orphan")
    login_events = relationship("LoginEvent", back_populates="account", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_acc_risk_range"),
        CheckConstraint("avg_monthly_tx_amount >= 0", name="ck_acc_avg_amount_nonneg"),
        CheckConstraint("visibility IN ('full', 'partial', 'external_stub')", name="ck_acc_visibility_valid"),
    )


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    device_fingerprint = Column(String(128), nullable=False, index=True)
    device_name = Column(String(120), nullable=False)
    os = Column(String(64), nullable=False)
    browser = Column(String(64), nullable=False)
    is_trusted = Column(Boolean, default=True, nullable=False)
    first_seen = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    is_simulated = Column(Boolean, default=True, nullable=False)

    account = relationship("Account", back_populates="devices")

    __table_args__ = (
        UniqueConstraint("account_id", "device_fingerprint", name="uq_devices_account_fingerprint"),
    )


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(String(40), primary_key=True, index=True)  # e.g., TXN-10001
    sender_account_id = Column(
        String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    receiver_account_id = Column(
        String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amount = Column(Float, nullable=False)
    currency = Column(String(8), nullable=False, default="INR")
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    tx_type = Column(String(32), nullable=False, default="P2P")  # P2P, P2M, TRANSFER
    status = Column(String(32), nullable=False, default="completed")  # completed, flagged, under_review
    channel = Column(String(16), nullable=False, default="UPI")
    location = Column(String(120), nullable=False, default="Mumbai, IN")
    device_fingerprint = Column(String(128), nullable=True)
    notes = Column(String(256), nullable=True)
    risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(16), nullable=False, default="Low", index=True)
    confidence = Column(Float, nullable=False, default=0.0)
    ml_anomaly_score = Column(Float, nullable=False, default=0.0)
    rule_score = Column(Float, nullable=False, default=0.0)
    is_flagged = Column(Boolean, default=False, nullable=False, index=True)
    explanation_json = Column(Text, nullable=False, default="{}")
    ground_truth_label = Column(String(32), nullable=True)  # normal, upi_fraud, mule, cross_module
    scenario_tag = Column(String(64), nullable=True, index=True)
    data_source = Column(String(64), nullable=False, default="simulated")
    is_simulated = Column(Boolean, default=True, nullable=False)

    sender = relationship("Account", foreign_keys=[sender_account_id])
    receiver = relationship("Account", foreign_keys=[receiver_account_id])

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_tx_amount_positive"),
        CheckConstraint("sender_account_id <> receiver_account_id", name="ck_tx_distinct_accounts"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_tx_risk_range"),
        Index("idx_tx_sender_time", "sender_account_id", "timestamp"),
        Index("idx_tx_receiver_time", "receiver_account_id", "timestamp"),
        Index("idx_tx_flagged_time", "is_flagged", "timestamp"),
        Index("idx_tx_analytics_cover", "risk_level", "is_flagged", "timestamp", "amount"),
        Index("idx_tx_time_cover", "timestamp", "is_flagged", "amount"),
    )


class LoginEvent(Base):
    __tablename__ = "login_events"

    id = Column(String(40), primary_key=True, index=True)  # e.g., LOG-5001
    account_id = Column(String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    device_fingerprint = Column(String(128), nullable=False)
    device_name = Column(String(120), nullable=False)
    browser = Column(String(64), nullable=False)
    ip_address = Column(String(64), nullable=False)  # simulated network identifier
    approx_location = Column(String(120), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    login_status = Column(String(32), nullable=False)  # success, failed, mfa_challenge
    auth_method = Column(String(32), nullable=False)  # password, biometric, otp, pin
    risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(16), nullable=False, default="Low", index=True)
    confidence = Column(Float, nullable=False, default=0.0)
    is_suspicious = Column(Boolean, default=False, nullable=False, index=True)
    explanation_json = Column(Text, nullable=False, default="{}")
    ground_truth_label = Column(String(32), nullable=True)
    scenario_tag = Column(String(64), nullable=True, index=True)
    is_simulated = Column(Boolean, default=True, nullable=False)

    account = relationship("Account", back_populates="login_events")

    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_login_risk_range"),
        Index("idx_login_acc_time", "account_id", "timestamp"),
    )


class AccountRelationship(Base):
    __tablename__ = "account_relationships"

    id = Column(Integer, primary_key=True, index=True)
    source_account_id = Column(
        String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_account_id = Column(
        String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tx_count = Column(Integer, nullable=False, default=0)
    total_amount = Column(Float, nullable=False, default=0.0)
    avg_amount = Column(Float, nullable=False, default=0.0)
    first_tx_at = Column(DateTime(timezone=True), nullable=False)
    last_tx_at = Column(DateTime(timezone=True), nullable=False)
    min_hop_delay_minutes = Column(Float, nullable=True)
    relationship_risk_score = Column(Float, nullable=False, default=0.0)
    pattern_tags_json = Column(Text, nullable=False, default="[]")

    __table_args__ = (
        UniqueConstraint("source_account_id", "target_account_id", name="uq_account_rel_pair"),
        CheckConstraint("source_account_id <> target_account_id", name="ck_rel_distinct_accounts"),
    )


class MuleCluster(Base):
    __tablename__ = "mule_clusters"

    id = Column(String(32), primary_key=True, index=True)  # e.g., CLU-001
    cluster_name = Column(String(120), nullable=False)
    network_risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(16), nullable=False, default="Low", index=True)
    account_ids_json = Column(Text, nullable=False, default="[]")
    pattern_summary = Column(Text, nullable=False, default="")
    detected_patterns_json = Column(Text, nullable=False, default="[]")
    centrality_metrics_json = Column(Text, nullable=False, default="{}")
    explanation_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint("network_risk_score >= 0 AND network_risk_score <= 100", name="ck_clu_risk_range"),
    )


class FraudAlert(Base):
    __tablename__ = "fraud_alerts"

    id = Column(String(40), primary_key=True, index=True)  # e.g., ALT-1001
    module = Column(
        String(32), nullable=False, index=True
    )  # upi_fraud, money_mule, account_takeover, cross_module
    account_id = Column(String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id = Column(
        String(40), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    login_event_id = Column(
        String(40), ForeignKey("login_events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cluster_id = Column(
        String(32), ForeignKey("mule_clusters.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title = Column(String(200), nullable=False)
    severity = Column(String(16), nullable=False, index=True)  # Low, Medium, High, Critical
    risk_score = Column(Float, nullable=False, default=0.0)
    confidence = Column(Float, nullable=False, default=0.0)
    status = Column(String(32), nullable=False, default="New", index=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    sla_due_at = Column(DateTime(timezone=True), nullable=True)
    explanation_json = Column(Text, nullable=False, default="{}")
    detected_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_alert_risk_range"),
        Index("idx_alert_mod_status", "module", "status"),
    )


class Investigation(Base):
    __tablename__ = "investigations"

    id = Column(String(40), primary_key=True, index=True)  # e.g., INV-ACC-1024-001
    incident_title = Column(String(240), nullable=False)
    primary_account_id = Column(
        String(32), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    related_account_ids_json = Column(Text, nullable=False, default="[]")
    modules_involved_json = Column(Text, nullable=False, default="[]")
    overall_risk_score = Column(Float, nullable=False, default=0.0)
    risk_level = Column(String(16), nullable=False, default="Low", index=True)
    confidence = Column(Float, nullable=False, default=0.0)
    correlation_score = Column(Float, nullable=False, default=0.0)
    status = Column(
        String(32), nullable=False, default="New", index=True
    )  # New, Under Review, Escalated, Resolved, False Positive
    decision_summary = Column(String(240), nullable=True)
    summary_text = Column(Text, nullable=False, default="")
    explanation_json = Column(Text, nullable=False, default="{}")
    timeline_json = Column(Text, nullable=False, default="[]")
    recommended_steps_json = Column(Text, nullable=False, default="[]")
    scenario_tag = Column(String(64), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    evidences = relationship(
        "InvestigationEvidence", back_populates="investigation", cascade="all, delete-orphan"
    )
    notes = relationship("InvestigatorNote", back_populates="investigation", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("overall_risk_score >= 0 AND overall_risk_score <= 100", name="ck_inv_risk_range"),
        Index("idx_inv_status_risk", "status", "overall_risk_score"),
    )


class InvestigationEvidence(Base):
    __tablename__ = "investigation_evidence"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(
        String(40), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module = Column(String(32), nullable=False)
    evidence_type = Column(
        String(64), nullable=False
    )  # transaction, login_event, network_cluster, correlation_rule
    reference_id = Column(String(64), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(16), nullable=False)
    signal_weight = Column(Float, nullable=False, default=1.0)
    reliability_score = Column(Float, nullable=False, default=0.8)
    evidence_data_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    investigation = relationship("Investigation", back_populates="evidences")


class InvestigatorNote(Base):
    __tablename__ = "investigator_notes"

    id = Column(Integer, primary_key=True, index=True)
    investigation_id = Column(
        String(40), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_name = Column(String(120), nullable=False)
    note_text = Column(Text, nullable=False)
    decision_tag = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    investigation = relationship("Investigation", back_populates="notes")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username = Column(String(64), nullable=False)
    action = Column(String(120), nullable=False, index=True)
    resource_type = Column(String(64), nullable=False)
    resource_id = Column(String(64), nullable=False)
    details = Column(Text, nullable=False, default="")
    timestamp = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    __table_args__ = (Index("idx_audit_resource", "resource_type", "resource_id"),)


class TokenBlacklist(Base):
    __tablename__ = "token_blacklist"

    id = Column(Integer, primary_key=True, index=True)
    jti = Column(String(64), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
