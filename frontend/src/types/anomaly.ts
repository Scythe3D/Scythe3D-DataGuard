export interface MethodParam {
  name: string;
  label: string;
  kind: 'number' | 'integer' | 'date' | 'text';
  required?: boolean;
  default: number | string | null;
  minimum: number | null;
  maximum: number | null;
}

export interface MethodDescriptor {
  method: string;
  label: string;
  description: string;
  limitation: string;
  applicable_types: string[];
  params: MethodParam[];
}

export interface MethodListResponse {
  methods: MethodDescriptor[];
}

export interface AnomalyConfig {
  id: string;
  dataset_id: string;
  column_index: number;
  column_name: string | null;
  inferred_type: string | null;
  method: string;
  params: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface AnomalyConfigListResponse {
  configs: AnomalyConfig[];
}

export interface AnomalyConfigPayload {
  column_index: number;
  method: string;
  params: Record<string, unknown>;
  enabled: boolean;
}

export interface ConfigRunNote {
  config_id: string;
  column_index: number;
  column_name: string;
  method: string;
  status: 'completed' | 'skipped' | string;
  note: string | null;
  anomalies: number;
}

export interface AnomalyRunSummary {
  id: string;
  dataset_id: string;
  configs_run: number;
  columns_analyzed: number;
  records_evaluated: number;
  anomalies_found: number;
  started_at: string;
  finished_at: string;
}

export interface AnomalyRunListResponse {
  runs: AnomalyRunSummary[];
}

export interface AnomalyResult {
  id: number;
  run_id: string;
  config_id: string;
  column_index: number;
  column_name: string;
  row_index: number;
  row_number: number;
  original_value: string;
  method: string;
  observed_value: string;
  expected: string;
  explanation: string;
  detected_at: string;
}

export interface AnomalyRunDetail {
  run: AnomalyRunSummary;
  notes: ConfigRunNote[];
  anomalies: AnomalyResult[];
  anomalies_total: number;
  anomalies_returned: number;
}

export interface AnomalyFilters {
  column_index?: number;
  method?: string;
  search?: string;
  limit?: number;
  offset?: number;
}

export interface ColumnValues {
  column_index: number;
  column_name: string;
  inferred_type: string;
  values: string[];
  row_indices: number[];
  total_count: number;
  sampled: boolean;
}
