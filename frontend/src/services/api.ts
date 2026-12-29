import type { DatasetListResponse, DatasetSummary } from '../types/dataset';
import type { ColumnProfile, DatasetProfile } from '../types/profile';
import type {
  FailureFilters,
  RuleListResponse,
  RulePayload,
  RunDetail,
  RunListResponse,
  ValidationRule,
} from '../types/validation';
import type {
  AnomalyConfig,
  AnomalyConfigListResponse,
  AnomalyConfigPayload,
  AnomalyFilters,
  AnomalyRunDetail,
  AnomalyRunListResponse,
  ColumnValues,
  MethodListResponse,
} from '../types/anomaly';
import type { AuthUser, HealthResponse } from '../types/api';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? import.meta.env.BASE_URL.replace(/\/$/, '');

export class ApiError extends Error {
  readonly status: number;
  readonly payload: unknown;

  constructor(status: number, message: string, payload: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    credentials: 'include',
    headers: { Accept: 'application/json' },
    ...options,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/api/auth')) {
      window.dispatchEvent(new Event('dg:unauthorized'));
    }
    const detail = body?.detail;
    const message =
      typeof detail === 'string'
        ? detail
        : typeof detail === 'object' && detail !== null && 'message' in detail
          ? String((detail as { message: unknown }).message)
          : `Request failed with status ${response.status}`;
    throw new ApiError(response.status, message, detail);
  }

  return body as T;
}

export async function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/api/health');
}

export async function getMe(): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/me');
}

export async function login(username: string, password: string): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
}

export async function register(username: string, password: string): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
}

export async function demoLogin(): Promise<AuthUser> {
  return request<AuthUser>('/api/auth/demo', { method: 'POST' });
}

export async function logout(): Promise<void> {
  await request<void>('/api/auth/logout', { method: 'POST' });
}

export async function listDatasets(): Promise<DatasetSummary[]> {
  const response = await request<DatasetListResponse>('/api/datasets');
  return response.datasets;
}

export async function uploadDataset(file: File, sheetName?: string): Promise<DatasetSummary> {
  const formData = new FormData();
  formData.append('file', file);
  if (sheetName) {
    formData.append('sheet_name', sheetName);
  }
  return request<DatasetSummary>('/api/datasets', { method: 'POST', body: formData });
}

export async function getDatasetProfile(datasetId: string): Promise<DatasetProfile> {
  return request<DatasetProfile>(`/api/datasets/${encodeURIComponent(datasetId)}/profile`);
}

export async function getColumnProfile(datasetId: string, columnIndex: number): Promise<ColumnProfile> {
  return request<ColumnProfile>(
    `/api/datasets/${encodeURIComponent(datasetId)}/columns/${encodeURIComponent(String(columnIndex))}`,
  );
}

export async function deleteDataset(datasetId: string): Promise<void> {
  await request<void>(`/api/datasets/${encodeURIComponent(datasetId)}`, { method: 'DELETE' });
}

function datasetPath(datasetId: string): string {
  return `/api/datasets/${encodeURIComponent(datasetId)}`;
}

function failureQuery(filters?: FailureFilters): string {
  if (!filters) return '';
  const params = new URLSearchParams();
  if (filters.column_index !== undefined) params.set('column_index', String(filters.column_index));
  if (filters.rule_id) params.set('rule_id', filters.rule_id);
  if (filters.failure_kind) params.set('failure_kind', filters.failure_kind);
  if (filters.search) params.set('search', filters.search);
  if (filters.limit !== undefined) params.set('limit', String(filters.limit));
  if (filters.offset !== undefined) params.set('offset', String(filters.offset));
  const query = params.toString();
  return query ? `?${query}` : '';
}

export async function listRules(datasetId: string): Promise<ValidationRule[]> {
  const response = await request<RuleListResponse>(`${datasetPath(datasetId)}/rules`);
  return response.rules;
}

export async function createRule(datasetId: string, payload: RulePayload): Promise<ValidationRule> {
  return request<ValidationRule>(`${datasetPath(datasetId)}/rules`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function updateRule(
  datasetId: string,
  ruleId: string,
  payload: RulePayload,
): Promise<ValidationRule> {
  return request<ValidationRule>(`${datasetPath(datasetId)}/rules/${encodeURIComponent(ruleId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function setRuleEnabled(
  datasetId: string,
  ruleId: string,
  enabled: boolean,
): Promise<ValidationRule> {
  return request<ValidationRule>(`${datasetPath(datasetId)}/rules/${encodeURIComponent(ruleId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
}

export async function deleteRule(datasetId: string, ruleId: string): Promise<void> {
  await request<void>(`${datasetPath(datasetId)}/rules/${encodeURIComponent(ruleId)}`, { method: 'DELETE' });
}

export async function runValidation(datasetId: string): Promise<RunDetail> {
  return request<RunDetail>(`${datasetPath(datasetId)}/validations`, { method: 'POST' });
}

export async function listRuns(datasetId: string): Promise<RunListResponse['runs']> {
  const response = await request<RunListResponse>(`${datasetPath(datasetId)}/validations`);
  return response.runs;
}

export async function getRunDetail(
  datasetId: string,
  runId: string,
  filters?: FailureFilters,
): Promise<RunDetail> {
  return request<RunDetail>(`${datasetPath(datasetId)}/validations/${encodeURIComponent(runId)}${failureQuery(filters)}`);
}

export async function getLatestRunDetail(
  datasetId: string,
  filters?: FailureFilters,
): Promise<RunDetail> {
  return request<RunDetail>(`${datasetPath(datasetId)}/validations/latest${failureQuery(filters)}`);
}

export function validationExportUrl(datasetId: string, runId: string): string {
  return `${API_BASE_URL}${datasetPath(datasetId)}/validations/${encodeURIComponent(runId)}/export`;
}

function anomalyQuery(filters?: AnomalyFilters): string {
  if (!filters) return '';
  const params = new URLSearchParams();
  if (filters.column_index !== undefined) params.set('column_index', String(filters.column_index));
  if (filters.method) params.set('method', filters.method);
  if (filters.search) params.set('search', filters.search);
  if (filters.limit !== undefined) params.set('limit', String(filters.limit));
  if (filters.offset !== undefined) params.set('offset', String(filters.offset));
  const query = params.toString();
  return query ? `?${query}` : '';
}

export async function listAnomalyMethods(datasetId: string): Promise<MethodListResponse['methods']> {
  const response = await request<MethodListResponse>(`${datasetPath(datasetId)}/anomaly-methods`);
  return response.methods;
}

export async function listAnomalyConfigs(datasetId: string): Promise<AnomalyConfig[]> {
  const response = await request<AnomalyConfigListResponse>(`${datasetPath(datasetId)}/anomaly-configs`);
  return response.configs;
}

export async function createAnomalyConfig(
  datasetId: string,
  payload: AnomalyConfigPayload,
): Promise<AnomalyConfig> {
  return request<AnomalyConfig>(`${datasetPath(datasetId)}/anomaly-configs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function updateAnomalyConfig(
  datasetId: string,
  configId: string,
  payload: AnomalyConfigPayload,
): Promise<AnomalyConfig> {
  return request<AnomalyConfig>(`${datasetPath(datasetId)}/anomaly-configs/${encodeURIComponent(configId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function setAnomalyConfigEnabled(
  datasetId: string,
  configId: string,
  enabled: boolean,
): Promise<AnomalyConfig> {
  return request<AnomalyConfig>(`${datasetPath(datasetId)}/anomaly-configs/${encodeURIComponent(configId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
}

export async function deleteAnomalyConfig(datasetId: string, configId: string): Promise<void> {
  await request<void>(`${datasetPath(datasetId)}/anomaly-configs/${encodeURIComponent(configId)}`, { method: 'DELETE' });
}

export async function runAnomalyDetection(datasetId: string): Promise<AnomalyRunDetail> {
  return request<AnomalyRunDetail>(`${datasetPath(datasetId)}/anomaly-runs`, { method: 'POST' });
}

export async function listAnomalyRuns(datasetId: string): Promise<AnomalyRunListResponse['runs']> {
  const response = await request<AnomalyRunListResponse>(`${datasetPath(datasetId)}/anomaly-runs`);
  return response.runs;
}

export async function getAnomalyRunDetail(
  datasetId: string,
  runId: string,
  filters?: AnomalyFilters,
): Promise<AnomalyRunDetail> {
  return request<AnomalyRunDetail>(
    `${datasetPath(datasetId)}/anomaly-runs/${encodeURIComponent(runId)}${anomalyQuery(filters)}`,
  );
}

export async function getLatestAnomalyRunDetail(
  datasetId: string,
  filters?: AnomalyFilters,
): Promise<AnomalyRunDetail> {
  return request<AnomalyRunDetail>(
    `${datasetPath(datasetId)}/anomaly-runs/latest${anomalyQuery(filters)}`,
  );
}

export async function deleteAnomalyRun(datasetId: string, runId: string): Promise<void> {
  await request<void>(`${datasetPath(datasetId)}/anomaly-runs/${encodeURIComponent(runId)}`, { method: 'DELETE' });
}

export async function getColumnValues(datasetId: string, columnIndex: number, limit = 5000): Promise<ColumnValues> {
  return request<ColumnValues>(
    `${datasetPath(datasetId)}/columns/${encodeURIComponent(String(columnIndex))}/values?limit=${limit}`,
  );
}

export function anomalyExportUrl(datasetId: string, runId: string): string {
  return `${API_BASE_URL}${datasetPath(datasetId)}/anomaly-runs/${encodeURIComponent(runId)}/export`;
}

export function datasetReportUrl(datasetId: string): string {
  return `${API_BASE_URL}${datasetPath(datasetId)}/report`;
}
