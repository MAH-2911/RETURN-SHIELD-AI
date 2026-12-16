export type UserRole =
  | 'System Administrator'
  | 'Investigation Supervisor'
  | 'Senior Fraud Analyst'
  | 'Fraud Analyst'

export interface UserPublic {
  id: string
  user_code: string
  full_name: string
  email: string
  role: UserRole
  is_active: boolean
  last_login?: string | null
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in_minutes: number
  user: UserPublic
}

export type RiskCategory = 'Low' | 'Medium' | 'High' | 'Critical'

export interface ReturnClaim {
  _id: string
  claim_id: string
  customer_id: string
  order_id: string
  product_sku?: string
  product_name: string
  return_reason_category: string
  return_reason_text: string
  refund_amount_inr: number
  courier_inbound_weight_grams?: number | null
  status: string
  risk_score?: number | null
  risk_category?: RiskCategory | null
  confidence?: number | null
  data_completeness?: number | null
  latest_investigation_id?: string | null
  assigned_analyst?: string
  created_at: string
  updated_at: string
  is_synthetic?: boolean
}

export interface AgentFinding {
  finding_id: string
  classification: 'OBSERVED' | 'INFERRED' | 'HYPOTHESIS'
  description: string
  source_ref: string
  confidence: number
}

export interface AgentExecution {
  execution_id: string
  investigation_id: string
  claim_id: string
  agent_code: string
  agent_name: string
  status: 'completed' | 'partial' | 'failed' | 'skipped'
  execution_time_ms: number
  inputs_summary: Record<string, unknown>
  tools_used: string[]
  outputs: Record<string, unknown>
  findings: AgentFinding[]
  evidence_refs: string[]
  error_message?: string | null
  fallback_used: boolean
  executed_at: string
}

export interface RiskFactorBreakdown {
  factor_key: string
  factor_name: string
  weight_percent: number
  raw_factor_score: number
  weighted_contribution: number
  is_missing: boolean
  is_significant: boolean
  evidence_summary: string
  evidence_refs: string[]
}

export interface RiskAssessment {
  assessment_id: string
  claim_id: string
  investigation_id: string
  composite_score: number
  risk_category: RiskCategory
  confidence: number
  data_completeness: number
  critical_rule_applied: string
  factors: RiskFactorBreakdown[]
  missing_evidence: string[]
  counter_evidence: string[]
  calibrated_probability_available: boolean
  calibrated_probability_note?: string
  calculated_at: string
}

export interface EvidenceRecord {
  evidence_id: string
  claim_id: string
  filename: string
  content_type: string
  sha256: string
  file_size_bytes: number
  duplicate_matches?: Array<{
    evidence_id: string
    claim_id: string
    filename: string
    match_type: string
    hamming_distance: number
  }>
  analyst_note?: string
  uploaded_by: string
  uploaded_at: string
  analysis: {
    width: number
    height: number
    format: string
    sharpness_score: number
    exif_present: boolean
    exif_metadata: Record<string, string>
    exif_policy_note: string
    phash: string
    dhash: string
    ahash: string
    phash_similarity_pct: number | null
    histogram_similarity_pct: number | null
    diff_regions: string[]
    ocr_available: boolean
    ocr_status: string
    ocr_text: string
    ocr_metadata?: {
      tesseract_version?: string | null
      ocr_quality?: string
      ocr_word_count?: number
      ocr_mean_confidence?: number
      ocr_rotation_corrected_deg?: number
      ocr_preprocessing_applied?: string[]
      detected_document_type?: string
      detected_order_ids?: string[]
      detected_skus?: string[]
      detected_amounts_inr?: number[]
      detected_weights_grams?: number[]
      detected_serials?: string[]
    }
    evidentiary_disclaimer: string
  }
}

export interface PolicyDoc {
  version: string
  description: string
  is_active: boolean
  effective_from: string
  updated_by: string
  weights: {
    behavioral_anomalies: number
    graph_relationship_risk: number
    visual_evidence_mismatch: number
    return_frequency_velocity: number
    claim_order_inconsistency: number
  }
  thresholds: {
    medium_risk_min: number
    high_risk_min: number
    critical_risk_min: number
    high_value_claim_inr: number
    return_count_90d_trigger: number
    return_ratio_trigger: number
    default_return_window_days: number
    min_orders_for_behavioral_baseline: number
  }
  category_rules: Array<{
    category: string
    return_window_days: number
    require_photo_above_inr: number
    require_serial_check_above_inr: number
    baseline_return_rate: number
  }>
}
