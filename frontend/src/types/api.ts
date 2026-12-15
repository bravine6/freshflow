// Hand-written mirror of backend/app/schemas/*.py. Kept in one file deliberately so a
// backend schema change is easy to diff against here -- there is no OpenAPI codegen step
// in this build. Field names and nullability match the real Pydantic models exactly
// (verified by reading backend/app/schemas/*.py directly, not guessed from the UI mockups).

// ---- common ----
export interface ErrorDetail {
  error?: string
  detail?: string
  evidence_id?: string
}

// ---- health ----
export interface LivenessOut {
  live: boolean
}
export interface ReadinessOut {
  ready: boolean
  database: string
}
export interface LatestImportBatchOut {
  entity_id: string
  status: string
  quality_status: string
  finished_at: string | null
}
export interface LatestForecastRunOut {
  entity_id: string
  validity: string
  origin_date: string
}
export interface PipelineHealthOut {
  organisation_id: string
  latest_import_batch: LatestImportBatchOut | null
  source_file_retrieval: Record<string, string>
  model_eligibility_counts: Record<string, number>
  latest_forecast_run: LatestForecastRunOut | null
  trading_calendar_configured: boolean
  time_to_cutoff_note: string
}

// ---- platform ----
export interface ReadinessCheckOut {
  key: string
  label: string
  met: boolean
  real_count: number | null
  owner: string
  note: string
}
export interface ReleaseStatusOut {
  release_mode: string
  r1_blocked: boolean
  r1_blocked_reason: string
  evidence_id: string
  stores_provisioned: number
  readiness: ReadinessCheckOut[]
}

// ---- masters (backend/app/schemas/masters.py) ----
export interface StoreOut {
  entity_id: string
  external_store_code: string | null
  timezone: string | null
  calendar_setting_id: string | null
}
export interface SupplierOut {
  entity_id: string
  name: string
  contact_ref: string | null
}
export interface SupplierProductTermOut {
  entity_id: string
  store_id: string
  supplier_id: string
  product_id: string
  pack_size: number | null
  minimum_order_qty: number | null
  lead_time_days: number | null
  cutoff_time: string | null
  currency: string | null
  price: number | null
  effective_from: string
  effective_until: string | null
}
export interface BusinessSettingVersionOut {
  entity_id: string
  store_id: string | null
  setting_kind: string
  payload: Record<string, unknown>
  effective_from: string
  effective_until: string | null
  is_draft: boolean
}
export interface StockLotOut {
  entity_id: string
  store_id: string
  product_id: string
  package_date: string | null
  package_date_meaning: string | null
  policy_estimated_expiry_at: string | null
  quantity_on_hand: number
  unit: string
}
export interface StockReconciliationOut {
  entity_id: string
  store_id: string
  expected_closing_stock: number | null
  observed_closing_stock: number | null
  residual_quantity: number | null
  status: string
  computed_at: string
}

// ---- receiving (backend/app/schemas/receiving.py) ----
export interface IncomingOrderLineOut {
  entity_id: string
  store_id: string
  supplier_id: string
  product_id: string
  confirmed_quantity: number | null
  unit: string
  expected_arrival_at: string | null
  version_no: number
  superseded: boolean
  closed_short_at: string | null
  closed_short_reason: string | null
}
export interface ExternalOrderEventOut {
  entity_id: string
  store_id: string
  supplier_id: string
  incoming_order_line_id: string
  event_type: string
  occurred_at: string
  notes: string | null
}
export interface ReceiptLineOut {
  entity_id: string
  store_id: string
  incoming_order_line_id: string | null
  product_id: string
  lot_id: string | null
  delivered_quantity: number
  accepted_quantity: number
  rejected_quantity: number
  unit: string
  received_at: string
  package_date: string | null
  condition_notes: string | null
}
export interface WasteEventOut {
  entity_id: string
  store_id: string
  product_id: string
  lot_id: string | null
  quantity: number
  unit: string
  reason_code: string
  cost_amount: number | null
  currency: string | null
  occurred_at: string
}

// ---- sources ----
export interface SourceDatasetOut {
  entity_id: string
  namespace: string
  license: string
  pinned_revision: string
  publisher_url: string
  registered_at: string
}
export interface SourceFileOut {
  entity_id: string
  source_dataset_id: string
  filename: string
  sha256: string
  byte_count: number
  row_count_published: number
  retrieval_status: 'not_retrieved' | 'retrieval_failed' | 'retrieved'
  retrieved_at: string | null
  retrieval_failure_reason: string | null
}
export type ImportProcessingStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled'
export type ImportQualityStatus = 'not_assessed' | 'accepted' | 'accepted_with_exclusions' | 'rejected'
export interface ImportBatchOut {
  entity_id: string
  source_file_id: string
  idempotency_key: string
  status: ImportProcessingStatus
  quality_status: ImportQualityStatus
  started_at: string
  finished_at: string | null
  total_source_rows: number
  accepted_rows: number
  rejected_rows: number
  duplicate_rows: number
  failure_reason: string | null
}
export interface ImportRejectionOut {
  entity_id: string
  source_row_locator: string
  reason_code: string
  reason_detail: string
}
export interface TriggerBulkImportResponse {
  import_batch_id: string
  status: ImportProcessingStatus
  message: string
}

// ---- series ----
export interface SeriesOut {
  entity_id: string
  encoded_store_ref: string
  encoded_product_ref: string
  first_observed_date: string
  last_observed_date: string
}
export interface SalesObservationOut {
  entity_id: string
  event_date: string
  grain: string
  hour_index: number | null
  sale_amount_source_scale: number
  unit_label: string
  source_row_locator: string
}

// ---- registry ----
export type ModelEligibilityStatus = 'not_assessed' | 'eligible' | 'ineligible'
export interface ModelVersionOut {
  entity_id: string
  source_dataset_id: string | null
  candidate_code: string
  display_name: string
  track: string
  config: Record<string, unknown>
  eligibility_status: ModelEligibilityStatus
  ineligibility_reason: string | null
  artefact_uri: string | null
  registered_at: string
}
export interface TrackEligibilityOut {
  track: string
  eligible: boolean
  reason: string
}
export interface RegisterCandidatesResponse {
  created: number
  skipped: number
  real_series_on_file: number
  track_eligibility: TrackEligibilityOut[]
}

// ---- forecasts ----
export type ForecastValidityStatus = 'not_generated' | 'valid' | 'blocked' | 'stale' | 'failed'
export interface ForecastRunOut {
  entity_id: string
  model_version_id: string
  origin_date: string
  horizon_days: number
  information_cutoff_at: string
  validity: ForecastValidityStatus
  block_reason: string | null
  requested_at: string
  completed_at: string | null
}
export interface ForecastValueOut {
  entity_id: string
  series_id: string
  target_date: string
  quantile: number
  value_normalised_scale: number | null
  unit_label: string
}
export interface ModelEvaluationOut {
  entity_id: string
  model_version_id: string
  split_name: string
  cohort: string
  mae: number | null
  wape: number | null
  signed_bias: number | null
  pinball_loss: number | null
  coverage: number | null
  executed_at: string
}
export interface RequestForecastRequest {
  model_version_id?: string
  candidate_code: string
  track: string
  origin_date?: string | null
}

// ---- recommendations / exports (R1 structural block) ----
export interface BlockedListOut {
  items: unknown[]
  r1_blocked: boolean
  reason: string
  evidence_id: string
}

// ---- audit ----
export type AuditDecision = 'allowed' | 'denied'
export interface AuditRecordOut {
  entity_id: string
  actor_user_id: string | null
  action_code: string
  target_entity_type: string
  target_entity_id: string | null
  decision: AuditDecision
  occurred_at: string
}
