export type UserRole =
  | 'admin'
  | 'System Administrator'
  | 'Investigation Supervisor'
  | 'Senior Fraud Analyst'
  | 'Fraud Analyst'
  | 'Delivery Agent'

export type AccessStatus = 'allowed' | 'denied'

export type ThemeMode = 'dark' | 'light'

export interface UserPreferences {
  theme: ThemeMode
  is_default?: boolean
}

export interface UserPublic {
  id: string
  user_code: string
  full_name: string
  email: string
  role: UserRole
  is_active: boolean
  email_verified?: boolean
  access_status?: AccessStatus
  access_updated_at?: string | null
  access_updated_by?: string | null
  last_login?: string | null
  created_at: string
  preferences?: UserPreferences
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
  investigation_status?: string
  forwarded_to_supervisor?: boolean
  forwarded_at?: string | null
  forwarded_by?: string | null
  supervisor_review_status?: string
  delivery_feedback_status?: string
  delivery_feedback_locked?: boolean
  delivery_feedback_reopened?: boolean
  delivery_feedback_submitted_at?: string | null
  delivery_feedback_requested_note?: string | null
  supervisor_feedback_to_analyst?: string | null
  assigned_analyst?: string
  assigned_delivery_agent_id?: string | null
  delivery_agent_name?: string | null
  delivery_agent_eligible?: boolean
  assignment_status?: string
  assignment_method?: string | null
  assigned_at?: string | null
  assignment_email_status?: string | null
  assignment_email_error?: string | null
  report_email_status?: string | null
  report_email_error?: string | null
  latest_report_version?: string | null
  investigation_notes?: Array<{
    note_id: string
    author_id: string
    author_name: string
    author_email: string
    author_role: string
    note: string
    created_at: string
  }>
  final_decision?: string | null
  final_decision_justification?: string | null
  final_decision_by_name?: string | null
  final_decision_at?: string | null
  evidence_count?: number
  customer_evidence_count?: number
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
  original_filename?: string
  content_type: string
  verified_format?: string
  evidence_category?: string
  evidence_source?: string
  evidence_description?: string | null
  uploaded_by_role?: string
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

export type EmailDeliveryStatus = 'sent' | 'pending' | 'failed' | 'recipient_not_assigned'

export interface EmailDeliverySummary {
  delivery_id?: string | null
  claim_id: string
  notification_type?: string
  report_id?: string
  report_version?: string
  current_report_version?: string
  status: EmailDeliveryStatus
  recipient_agent_id?: string | null
  recipient_name?: string | null
  recipient_email?: string | null
  trigger_mode?: string
  attempt_count?: number
  duplicate_prevented?: boolean
  sent_at?: string | null
  error_message?: string | null
  assignment_notification?: {
    delivery_id?: string
    status: EmailDeliveryStatus
    attempt_count?: number
    sent_at?: string | null
    error_message?: string | null
    created_at?: string | null
  } | null
  history?: Array<{
    delivery_id: string
    notification_type?: string
    status: EmailDeliveryStatus
    trigger_mode?: string
    report_version?: string
    sent_at?: string | null
    created_at?: string | null
    error_message?: string | null
  }>
}

export interface DeliveryFeedbackItem {
  feedback_id: string
  claim_id: string
  delivery_agent_id: string
  delivery_agent_name: string
  inspection_status: string
  product_condition: string
  packaging_condition: string
  tampering_or_usage_flag: string
  observations: string
  evidence_ids: string[]
  evidence_metadata?: Array<{
    evidence_id: string
    filename: string
    content_type?: string
    file_size_bytes?: number
    uploaded_at?: string
  }>
  remarks?: string | null
  is_active?: boolean
  version?: number
  reopened_reason?: string | null
  is_update?: boolean
  submitted_at: string
  updated_at?: string
}

export interface DeliveryAgentClaimView {
  claim_id: string
  order_id: string
  product_sku?: string
  product_name: string
  return_reason_category: string
  status: string
  assignment_status?: string
  assigned_delivery_agent_id?: string
  assigned_at?: string | null
  delivery_feedback_status: string
  delivery_feedback_locked?: boolean
  delivery_feedback_reopened?: boolean
  delivery_feedback_submitted_at?: string | null
  delivery_feedback_requested_note?: string | null
  shipping_city: string
  shipping_pin: string
  outbound_weight_grams?: number | null
  handling_instructions: string
  latest_feedback?: DeliveryFeedbackItem | null
  created_at: string
  updated_at?: string
}

export interface SupervisorDecisionItem {
  decision_id: string
  claim_id: string
  supervisor_id?: string
  supervisor_name?: string
  analyst_name?: string
  action?: string
  decision: string
  notes: string
  justification?: string
  ground_truth_label?: string
  decided_at: string
}

export interface AssignmentHistoryItem {
  assignment_id: string
  claim_id: string
  previous_delivery_agent_id?: string | null
  new_delivery_agent_id?: string | null
  assignment_method: string
  status: string
  assigned_by_email: string
  reason: string
  assigned_at: string
}

export interface ChatSourceItem {
  title: string
  source_type: string
  reference: string
  section: string
  relevance?: number | null
  origin_kind: 'project_documentation' | 'live_operational_data' | 'ai_explanation'
}

export interface ChatMessageItem {
  message_id: string
  conversation_id: string
  user_code: string
  role: 'user' | 'assistant'
  content: string
  sources: ChatSourceItem[]
  retrieval_meta?: {
    provider?: string
    model?: string
    provider_status?: string
    embedding_provider?: string
    embedding_model?: string
    embedding_fallback?: boolean
    vector_backend?: string
    retrieved_chunk_count?: number
    live_tools_used?: string[]
    grounded?: boolean
    prompt_injection_flagged?: boolean
    latency_ms?: number
  }
  feedback?: {
    rating: 'helpful' | 'unhelpful'
    comment?: string | null
    updated_at?: string
  } | null
  created_at: string
}

export interface ChatConversationItem {
  conversation_id: string
  user_code: string
  user_role: string
  title: string
  summary?: string
  message_count: number
  created_at: string
  updated_at: string
  last_message_at: string
}

export interface ChatbotHealthResponse {
  status: string
  enabled: boolean
  mongodb_connected: boolean
  vector_backend: string
  atlas_vector_search: boolean
  llm_provider: string
  llm_model: string
  embedding_provider: string
  embedding_model: string
  embedding_dimensions: number
  api_key_configured: boolean
  indexed_documents: number
  indexed_chunks: number
  rate_limit_rpm: number
}

export interface KnowledgeDocumentItem {
  document_id: string
  title: string
  source_type: string
  source_path: string
  classification: string
  allowed_roles: string[]
  file_ext: string
  file_size_bytes: number
  status: 'queued' | 'indexing' | 'indexed' | 'failed'
  chunk_count: number
  embedding_provider?: string
  embedding_model?: string
  embedding_fallback?: boolean
  last_indexed_at?: string | null
  error_message?: string | null
  is_system_doc?: boolean
  uploaded_by?: string
  updated_at?: string
}

export interface KnowledgeIngestionJobItem {
  job_id: string
  document_id: string
  doc_title: string
  trigger: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  chunk_count: number
  error_message?: string | null
  triggered_by?: string
  started_at: string
  completed_at?: string | null
}

export interface BulkImportPreviewRow {
  row_number: number
  status: 'valid' | 'invalid' | 'duplicate'
  existing_claim_id?: string | null
  customer_name: string
  customer_email: string
  order_id: string
  product_sku: string
  product_name?: string
  return_reason_category: string
  refund_amount_inr?: number | null
  evidence_filenames?: string[]
  evidence_description?: string | null
  evidence_status?: 'none' | 'matched' | 'missing_or_invalid'
  evidence_items?: Array<{
    filename: string
    valid: boolean
    image_key?: string | null
    format?: string
    width?: number
    height?: number
    sha256?: string
    error?: string | null
  }>
  missing_fields: string[]
  errors: string[]
}

export interface BulkImportPreviewResponse {
  preview_id: string
  filename: string
  is_zip_package?: boolean
  workbook_name?: string
  total_rows: number
  valid_rows: number
  invalid_rows: number
  duplicate_rows: number
  total_evidence_images?: number
  matched_evidence_images?: number
  missing_image_references?: number
  unreferenced_image_files?: string[]
  invalid_or_corrupted_images?: number
  invalid_image_details?: Array<{ filename: string; error: string }>
  duplicate_image_groups?: string[][]
  can_confirm: boolean
  error_report_available: boolean
  rows: BulkImportPreviewRow[]
  expires_at: string
}

export interface BulkImportRecord {
  import_id: string
  preview_id: string
  filename: string
  is_zip_package?: boolean
  uploaded_by_user_code: string
  uploaded_by_email: string
  total_rows: number
  valid_rows: number
  invalid_rows: number
  duplicate_rows: number
  successful_count: number
  failed_count: number
  images_imported_count?: number
  images_failed_count?: number
  assignments_completed: number
  assignments_pending: number
  email_sent_count?: number
  email_failed_count?: number
  status: string
  imported_claim_ids: string[]
  created_claim_summaries?: Array<{
    claim_id: string
    order_id: string
    customer_id: string
    product_sku: string
    status: string
    assignment_status: string
    assigned_delivery_agent_id?: string | null
    delivery_agent_name?: string | null
    evidence_count?: number
    evidence_ids?: string[]
  }>
  error_summary?: string[]
  created_at: string
  completed_at?: string | null
}
