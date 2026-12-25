from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field


ClaimStatus = Literal[
    "NEW",
    "DELIVERY_AGENT_ASSIGNED",
    "INVESTIGATION_IN_PROGRESS",
    "INVESTIGATION_COMPLETED",
    "FORWARDED_TO_SUPERVISOR",
    "AWAITING_DELIVERY_AGENT_FEEDBACK",
    "READY_FOR_SUPERVISOR_REVIEW",
    "ADDITIONAL_INVESTIGATION_REQUIRED",
    "ACCEPTED",
    "REJECTED",
]

RiskCategory = Literal["Low", "Medium", "High", "Critical"]

SupervisorDecisionAction = Literal[
    "ACCEPTED",
    "REJECTED",
]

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


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone_masked: str | None = Field(default=None, max_length=24)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    pin_code: str | None = Field(default=None, min_length=5, max_length=12)
    address_line: str | None = Field(default=None, min_length=4, max_length=200)
    upi_verified: bool | None = None
    device_ids: list[str] | None = None
    ip_addresses: list[str] | None = None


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


class OrderUpdate(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=20)
    order_value_inr: float | None = Field(default=None, gt=0)
    payment_method: Literal["UPI", "Card (Tokenized)", "NetBanking", "COD"] | None = None
    delivered_at: datetime | None = None
    outbound_weight_grams: float | None = Field(default=None, gt=0)
    shipping_city: str | None = None
    shipping_pin: str | None = None


class ReturnClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: str | None = Field(default=None, pattern=r"^CLM-\d{4,6}$")
    customer_id: str
    order_id: str
    product_sku: str | None = Field(default=None, max_length=64)
    return_reason_category: str = Field(min_length=2, max_length=80)
    return_reason_text: str = Field(min_length=5, max_length=1000)
    refund_amount_inr: float = Field(gt=0)
    courier_inbound_weight_grams: float | None = Field(default=None, ge=0)
    return_request_date: str | None = Field(default=None, max_length=32)
    external_request_id: str | None = Field(default=None, max_length=64)
    assigned_analyst: str | None = None
    is_synthetic: bool = False


class ReturnClaimUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    return_reason_text: str | None = Field(default=None, min_length=5, max_length=1000)
    courier_inbound_weight_grams: float | None = Field(default=None, ge=0)
    assigned_analyst: str | None = None
    investigation_note: str | None = Field(default=None, min_length=2, max_length=2000)


class AnalystNoteCreate(BaseModel):
    note: str = Field(min_length=3, max_length=2000)


class ForwardToSupervisorRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)


class AdminReassignDeliveryAgentRequest(BaseModel):
    delivery_agent_id: str | None = None
    reason: str = Field(min_length=5, max_length=500)
    force_reassign: bool = False


class DeliveryAgentFeedbackCreate(BaseModel):
    inspection_status: Literal[
        "Parcel Inspected",
        "Damaged Packaging Observed",
        "Item Condition Verified",
        "Mismatch / Missing Suspected",
        "Follow-Up Info Provided",
    ]
    product_condition: Literal[
        "Intact / Unused",
        "Used / Worn",
        "Physically Damaged",
        "Wrong Item Inside",
        "Missing Parts / Empty",
    ]
    packaging_condition: Literal[
        "Factory Sealed",
        "Opened / Resealed",
        "Torn / Crushed",
        "Tampered Label",
    ]
    tampering_or_usage_flag: Literal[
        "None",
        "Used Product",
        "Damaged",
        "Missing Item",
        "Tampered Seal",
    ] = "None"
    observations: str = Field(min_length=5, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=10)
    remarks: str | None = Field(default=None, max_length=1000)


class SupervisorDecisionRequest(BaseModel):
    decision: SupervisorDecisionAction
    justification: str = Field(min_length=5, max_length=2000)
    ground_truth_label: Literal[
        "Confirmed Fraud",
        "Legitimate Return",
        "Inconclusive",
        "Pending",
    ] | None = None


class SupervisorRequestClarification(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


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


SimulationScenarioType = Literal[
    "normal_customer",
    "repeated_refund_claims",
    "empty_box_allegation",
    "product_swapping_indicators",
    "multiple_account_activity",
    "suspicious_device_relationships",
    "high_return_frequency",
]


class SimulationRequest(BaseModel):
    scenario_type: SimulationScenarioType
    customer_name: str = Field(default="Synthetic Test Subject", min_length=2, max_length=100)
    product_sku: str | None = Field(default=None, max_length=40)
    refund_amount_inr: float | None = Field(default=None, gt=0, le=10_000_000)
    include_evidence: bool = True
    claims_90d_override: int | None = Field(default=None, ge=0, le=100)
    flagged_links_override: int | None = Field(default=None, ge=0, le=50)
    persist_claim: bool = False
    custom_notes: str | None = Field(default=None, max_length=1000)


class SimulationCreateRequest(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=4, max_length=1000)
    scenario_type: SimulationScenarioType
    customer_name: str = Field(default="Synthetic Test Subject", min_length=2, max_length=100)
    product_sku: str | None = Field(default=None, max_length=40)
    refund_amount_inr: float | None = Field(default=None, gt=0, le=10_000_000)
    include_evidence: bool = True
    claims_90d_override: int | None = Field(default=None, ge=0, le=100)
    flagged_links_override: int | None = Field(default=None, ge=0, le=50)
    custom_notes: str | None = Field(default=None, max_length=1000)


class SimulationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, min_length=4, max_length=1000)
    scenario_type: SimulationScenarioType | None = None
    customer_name: str | None = Field(default=None, min_length=2, max_length=100)
    product_sku: str | None = Field(default=None, max_length=40)
    refund_amount_inr: float | None = Field(default=None, gt=0, le=10_000_000)
    include_evidence: bool | None = None
    claims_90d_override: int | None = Field(default=None, ge=0, le=100)
    flagged_links_override: int | None = Field(default=None, ge=0, le=50)
    custom_notes: str | None = Field(default=None, max_length=1000)


class EvidenceNoteUpdate(BaseModel):
    analyst_note: str = Field(min_length=2, max_length=1000)


class SystemSettingsUpdate(BaseModel):
    llm_provider: Literal["none", "gemini", "openai", "openrouter"] | None = None
    llm_model: str | None = None
    high_risk_min: int | None = Field(default=None, ge=40, le=79)
    critical_risk_min: int | None = Field(default=None, ge=70, le=95)
    rate_limit_rpm: int | None = Field(default=None, ge=30, le=2000)
    enable_ocr: bool | None = None
    enable_isolation_forest: bool | None = None
