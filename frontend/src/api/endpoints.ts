// One typed function per real backend route (backend/app/api/routers/*.py). Grouped by
// router so a screen only imports what it actually calls. `demoUser` is always the
// externalSubject from useIdentity() -- see identity.tsx.
import { api } from './client'
import type {
  AuditRecordOut, BlockedListOut, BusinessSettingVersionOut, ExternalOrderEventOut, ForecastRunOut,
  ForecastValueOut, ImportBatchOut, ImportRejectionOut, IncomingOrderLineOut, LivenessOut, ModelEvaluationOut, ModelVersionOut,
  PipelineHealthOut, ReadinessOut, ReceiptLineOut, RegisterCandidatesResponse, ReleaseStatusOut,
  RequestForecastRequest, SalesObservationOut, SeriesOut, SourceDatasetOut, SourceFileOut, StockLotOut,
  StockReconciliationOut, StoreOut, SupplierOut, SupplierProductTermOut, TriggerBulkImportResponse, WasteEventOut,
} from '../types/api'

export const health = {
  live: (u: string) => api(u).get<LivenessOut>('/health/live'),
  ready: (u: string) => api(u).get<ReadinessOut>('/health/ready'),
  pipeline: (u: string) => api(u).get<PipelineHealthOut>('/health/pipeline'),
}

export const platform = {
  releaseStatus: (u: string) => api(u).get<ReleaseStatusOut>('/platform/release-status'),
}

export const sources = {
  listDatasets: (u: string) => api(u).get<SourceDatasetOut[]>('/source-datasets'),
  listFiles: (u: string) => api(u).get<SourceFileOut[]>('/source-files'),
  listImportBatches: (u: string) => api(u).get<ImportBatchOut[]>('/import-batches'),
  getImportBatch: (u: string, id: string) => api(u).get<ImportBatchOut>(`/import-batches/${id}`),
  getRejections: (u: string, id: string) => api(u).get<ImportRejectionOut[]>(`/import-batches/${id}/rejections`),
  triggerDisclosedSample: (u: string) => api(u).post<ImportBatchOut>('/import-batches/disclosed-sample'),
  triggerBulkImport: (u: string, sourceFileId: string, retry = false) =>
    api(u).post<TriggerBulkImportResponse>(`/source-files/${sourceFileId}/retrieve-and-import${retry ? '?retry=true' : ''}`),
}

export const series = {
  list: (u: string) => api(u).get<SeriesOut[]>('/series'),
  observations: (u: string, seriesId: string) => api(u).get<SalesObservationOut[]>(`/series/${seriesId}/observations`),
}

export const registry = {
  list: (u: string) => api(u).get<ModelVersionOut[]>('/model-versions'),
  get: (u: string, id: string) => api(u).get<ModelVersionOut>(`/model-versions/${id}`),
  assess: (u: string) => api(u).post<RegisterCandidatesResponse>('/model-versions/assess'),
  evaluations: (u: string) => api(u).get<ModelEvaluationOut[]>('/model-evaluations'),
}

export const forecasts = {
  list: (u: string) => api(u).get<ForecastRunOut[]>('/forecast-runs'),
  get: (u: string, id: string) => api(u).get<ForecastRunOut>(`/forecast-runs/${id}`),
  values: (u: string, id: string, seriesId?: string) =>
    api(u).get<ForecastValueOut[]>(`/forecast-runs/${id}/values${seriesId ? `?series_id=${encodeURIComponent(seriesId)}` : ''}`),
  request: (u: string, body: RequestForecastRequest) => api(u).post<ForecastRunOut>('/forecast-runs', body),
}

export const recommendations = {
  list: (u: string) => api(u).get<BlockedListOut>('/recommendations'),
  create: (u: string) => api(u).post<never>('/recommendations'),
  override: (u: string, id: string) => api(u).post<never>(`/recommendations/${id}/override`),
  approve: (u: string, id: string) => api(u).post<never>(`/recommendations/${id}/approve`),
  reject: (u: string, id: string) => api(u).post<never>(`/recommendations/${id}/reject`),
}

export const exportsApi = {
  list: (u: string) => api(u).get<BlockedListOut>('/exports'),
  create: (u: string) => api(u).post<never>('/exports'),
}

export const audit = {
  list: (u: string) => api(u).get<AuditRecordOut[]>('/audit-records'),
}

export const masters = {
  listStores: (u: string) => api(u).get<StoreOut[]>('/stores'),
  listSuppliers: (u: string) => api(u).get<SupplierOut[]>('/suppliers'),
  listSupplierProductTerms: (u: string) => api(u).get<SupplierProductTermOut[]>('/supplier-product-terms'),
  listBusinessSettings: (u: string) => api(u).get<BusinessSettingVersionOut[]>('/business-settings'),
  listStockLots: (u: string) => api(u).get<StockLotOut[]>('/stock-lots'),
  listStockReconciliations: (u: string) => api(u).get<StockReconciliationOut[]>('/stock-reconciliations'),
}

export const receiving = {
  listIncomingOrderLines: (u: string) => api(u).get<IncomingOrderLineOut[]>('/incoming-order-lines'),
  listExternalOrderEvents: (u: string) => api(u).get<ExternalOrderEventOut[]>('/external-order-events'),
  listReceiptLines: (u: string) => api(u).get<ReceiptLineOut[]>('/receipt-lines'),
  listWasteEvents: (u: string) => api(u).get<WasteEventOut[]>('/waste-events'),
  createReceiptLine: (u: string) => api(u).post<never>('/receipt-lines'),
  createWasteEvent: (u: string) => api(u).post<never>('/waste-events'),
}
