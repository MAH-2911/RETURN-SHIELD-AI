from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


FindingType = Literal["OBSERVED", "INFERRED", "HYPOTHESIS"]


class AgentFinding(BaseModel):
    finding_id: str
    classification: FindingType
    description: str
    source_ref: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)


class AgentExecutionResult(BaseModel):
    execution_id: str
    investigation_id: str
    claim_id: str
    agent_code: str
    agent_name: str
    status: Literal["completed", "partial", "failed", "skipped"]
    execution_time_ms: float
    inputs_summary: dict[str, Any] = Field(default_factory=dict)
    tools_used: list[str] = Field(default_factory=list)
    outputs: dict[str, Any] = Field(default_factory=dict)
    findings: list[AgentFinding] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    error_message: str | None = None
    fallback_used: bool = False
    executed_at: datetime


class RiskFactorBreakdown(BaseModel):
    factor_key: str
    factor_name: str
    weight_percent: int
    raw_factor_score: float = Field(ge=0.0, le=100.0)
    weighted_contribution: float = Field(ge=0.0, le=100.0)
    is_missing: bool = False
    is_significant: bool = False
    evidence_summary: str
    evidence_refs: list[str] = Field(default_factory=list)


class RiskAssessmentOut(BaseModel):
    assessment_id: str
    claim_id: str
    investigation_id: str
    composite_score: float = Field(ge=0.0, le=100.0)
    risk_category: Literal["Low", "Medium", "High", "Critical"]
    confidence: float = Field(ge=0.0, le=1.0)
    data_completeness: float = Field(ge=0.0, le=100.0)
    critical_rule_applied: str
    factors: list[RiskFactorBreakdown]
    missing_evidence: list[str] = Field(default_factory=list)
    counter_evidence: list[str] = Field(default_factory=list)
    calibrated_probability_available: bool = False
    calibrated_probability_note: str = (
        "Heuristic risk score only; calibrated fraud probability is withheld until sufficient verified post-dispute labels are collected."
    )
    calculated_at: datetime


class StructuredExplanationOut(BaseModel):
    investigation_summary: str = Field(min_length=10, max_length=2500)
    key_findings: list[str] = Field(default_factory=list)
    suspicious_indicators: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    evidence_gaps: list[str] = Field(default_factory=list)
    risk_explanation: str = Field(min_length=5, max_length=1500)
    recommended_action: str = Field(min_length=2, max_length=400)
    confidence_or_uncertainty: str = Field(min_length=3, max_length=800)
    human_review_required: bool = True
