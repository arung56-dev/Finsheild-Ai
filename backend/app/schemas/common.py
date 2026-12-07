from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class TransactionCreate(BaseModel):
    sender_account_id: str = Field(..., min_length=3, max_length=120)
    receiver_account_id: str = Field(..., min_length=3, max_length=120)
    amount: float = Field(..., gt=0, le=10_000_000)
    tx_type: str = Field(default="P2P", pattern="^(P2P|P2M|TRANSFER)$")
    channel: str = Field(default="UPI", pattern="^(UPI|IMPS|NEFT)$")
    location: str = Field(default="Mumbai, IN", max_length=120)
    device_fingerprint: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=256)
    bank_code: Optional[str] = Field(default=None, max_length=32)
    ifsc_prefix: Optional[str] = Field(default=None, max_length=16)
    data_source: str = Field(default="api_ingest", max_length=64)
    is_simulated: bool = Field(default=True)
    timestamp: Optional[datetime] = None


class LoginEventCreate(BaseModel):
    account_id: str = Field(..., min_length=3, max_length=32)
    device_fingerprint: str = Field(..., min_length=3, max_length=128)
    device_name: str = Field(..., min_length=2, max_length=120)
    browser: str = Field(default="Chrome 124", max_length=64)
    ip_address: str = Field(..., min_length=3, max_length=64)
    approx_location: str = Field(..., min_length=2, max_length=120)
    latitude: float = Field(default=19.0760, ge=-90, le=90)
    longitude: float = Field(default=72.8777, ge=-180, le=180)
    login_status: str = Field(default="success", pattern="^(success|failed|mfa_challenge)$")
    auth_method: str = Field(default="password", pattern="^(password|biometric|otp|pin)$")
    timestamp: Optional[datetime] = None


class InvestigationStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(New|Under Review|Escalated|Resolved|False Positive)$")
    decision_summary: Optional[str] = Field(default=None, max_length=240)


class InvestigatorNoteCreate(BaseModel):
    note_text: str = Field(..., min_length=2, max_length=2000)
    decision_tag: Optional[str] = Field(default=None, max_length=64)


class DemoScenarioRequest(BaseModel):
    scenario: str = Field(..., pattern="^(scenario_a|scenario_b|scenario_c)$")


class DemoResetRequest(BaseModel):
    confirm: str = Field(..., pattern="^RESET$")


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=120)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="analyst", pattern="^(admin|analyst|investigator)$")


class AccountSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    holder_name: str
    upi_id: str
    account_type: str
    home_location: str
    avg_monthly_tx_amount: float
    avg_tx_frequency: float
    status: str
    risk_score: float
    risk_level: str
    is_simulated: bool
