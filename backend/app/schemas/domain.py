from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, EmailStr, Field


ClaimStatus = Literal[
    "Queued for Agent Scoring",
    "In Investigation",
    "Pending Analyst Review",
    "Awaiting Evidence",
    "Escalated to Supervisor",
    "Approved Legitimate",
    "Confirmed Fraud",
    "Closed Inconclusive",
]

RiskCategory = Literal["Low", "Medium", "High", "Critical"]

AnalystDecisionType = Literal[
    "Request Additional Evidence",
    "Mark for Further Investigation",
    "Escalate to Supervisor",
    "Mark as Legitimate Return",
    "Mark Inconclusive",
    "Confirm Fraud After Review",
]


class CustomerCreate(BaseModel):
    customer_id: str | None = Field(default=None, pattern=r"^CUST-\d{4,6}$")
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone_masked: str = Field(default="+91-98XXXX1000", max_length=24)
    city: str = Field(min_length=2, max_length=80)
    pin_code: str = Field(min_length=5, max_length=12)
    address_line: str = Field(min_length=4, max_length=200)
    upi_verified: bool = True
    device_ids: list[str] = Field(default_factory=list)
    ip_addresses: list[str] = Field(default_factory=list)
    is_synthetic: bool = False


class ProductCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    price_inr: float = Field(gt=0)
    weight_grams: float = Field(gt=0, default=450.0)
    return_window_days: int = Field(ge=1, le=90, default=10)
    is_high_value: bool = False
    expected_ocr_tokens: list[str] = Field(default_factory=list)
    is_synthetic: bool = False


class OrderCreate(BaseModel):
    order_id: str | None = Field(default=None, pattern=r"^ORD-\d{4,6}$")
    customer_id: str
    sku: str
    quantity: int = Field(ge=1, le=20, default=1)
    order_value_inr: float = Field(gt=0)
    payment_method: Literal["UPI", "Card (Tokenized)", "NetBanking", "COD"] = "UPI"
    delivered_at: datetime | None = None
    outbound_weight_grams: float = Field(gt=0, default=520.0)
    shipping_city: str = "Pune"
    shipping_pin: str = "411038"
    device_id: str | None = None
    ip_address: str | None = None
    is_synthetic: bool = False


class ReturnClaimCreate(BaseModel):
    claim_id: str | None = Field(default=None, pattern=r"^CLM-\d{4,6}$")
    customer_id: str
    order_id: str
    return_reason_category: str = Field(min_length=2, max_length=80)
    return_reason_text: str = Field(min_length=5, max_length=1000)
    refund_amount_inr: float = Field(gt=0)
    courier_inbound_weight_grams: float | None = Field(default=None, ge=0)
    assigned_analyst: str | None = None
    is_synthetic: bool = False


class ReturnClaimUpdate(BaseModel):
    return_reason_text: str | None = Field(default=None, min_length=5, max_length=1000)
    courier_inbound_weight_grams: float | None = Field(default=None, ge=0)
    assigned_analyst: str | None = None
    status: ClaimStatus | None = None


class AnalystDecisionCreate(BaseModel):
    claim_id: str
    decision: AnalystDecisionType
    notes: str = Field(min_length=3, max_length=2000)
    ground_truth_label: Literal[
        "Confirmed Fraud",
        "Legitimate Return",
        "Inconclusive",
        "False Positive (Over-scored)",
        "Pending",
    ] | None = None


class PolicyWeights(BaseModel):
    behavioral_anomalies: int = Field(ge=0, le=100, default=25)
    graph_relationship_risk: int = Field(ge=0, le=100, default=25)
    visual_evidence_mismatch: int = Field(ge=0, le=100, default=25)
    return_frequency_velocity: int = Field(ge=0, le=100, default=15)
    claim_order_inconsistency: int = Field(ge=0, le=100, default=10)


class PolicyThresholds(BaseModel):
    medium_risk_min: int = Field(ge=10, le=50, default=30)
    high_risk_min: int = Field(ge=40, le=79, default=60)
    critical_risk_min: int = Field(ge=70, le=95, default=80)
    high_value_claim_inr: float = Field(gt=0, default=10000.0)
    return_count_90d_trigger: int = Field(ge=2, le=20, default=4)
    return_ratio_trigger: float = Field(gt=0, le=1.0, default=0.30)
    default_return_window_days: int = Field(ge=1, le=90, default=10)
    min_orders_for_behavioral_baseline: int = Field(ge=1, le=10, default=3)


class CategoryRule(BaseModel):
    category: str
    return_window_days: int = Field(ge=1, le=60, default=10)
    require_photo_above_inr: float = Field(ge=0, default=2500.0)
    require_serial_check_above_inr: float = Field(ge=0, default=15000.0)
    baseline_return_rate: float = Field(gt=0, le=1.0, default=0.08)


class PolicyCreate(BaseModel):
    version: str | None = None
    description: str = Field(min_length=4, max_length=400)
    weights: PolicyWeights = Field(default_factory=PolicyWeights)
    thresholds: PolicyThresholds = Field(default_factory=PolicyThresholds)
    category_rules: list[CategoryRule] = Field(default_factory=list)


class SimulationRequest(BaseModel):
    scenario_type: Literal[
        "normal_customer",
        "repeated_refund_claims",
        "empty_box_allegation",
        "product_swapping_indicators",
        "multiple_account_activity",
        "suspicious_device_relationships",
        "high_return_frequency",
    ]
    customer_name: str = Field(default="Synthetic Test Subject", max_length=100)
    product_sku: str | None = None
    refund_amount_inr: float | None = Field(default=None, gt=0)
    persist_claim: bool = False
    custom_notes: str | None = None


class EvidenceNoteUpdate(BaseModel):
    analyst_note: str = Field(min_length=2, max_length=1000)


class SystemSettingsUpdate(BaseModel):
    llm_provider: Literal["none", "openai", "openrouter"] = "none"
    llm_model: str = ""
    high_risk_min: int | None = Field(default=None, ge=40, le=79)
    critical_risk_min: int | None = Field(default=None, ge=70, le=95)
    rate_limit_rpm: int | None = Field(default=None, ge=30, le=2000)
    enable_ocr: bool = True
    enable_isolation_forest: bool = True
