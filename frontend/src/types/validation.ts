export type RuleType =
  | 'required'
  | 'unique'
  | 'type'
  | 'numeric_range'
  | 'length'
  | 'allowed_values'
  | 'pattern'
  | 'date_range'
  | 'email'
  | 'whitespace';

export interface ValidationRule {
  id: string;
  dataset_id: string;
  name: string;
  description: string;
  rule_type: RuleType | string;
  column_index: number;
  column_name: string | null;
  config: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface RuleListResponse {
  rules: ValidationRule[];
}

export interface RulePayload {
  name: string;
  description: string;
  rule_type: string;
  column_index: number;
  config: Record<string, unknown>;
  enabled: boolean;
}

export interface RuleResult {
  rule_id: string;
  rule_name: string;
  rule_type: string;
  column_index: number;
  column_name: string;
  records_evaluated: number;
  passing_records: number;
  failing_records: number;
  pass_percentage: number;
}

export type FailureKind = 'missing' | 'duplicate' | 'invalid';

export interface ValidationFailure {
  id: number;
  run_id: string;
  rule_id: string;
  rule_name: string;
  column_index: number;
  column_name: string;
  row_index: number;
  row_number: number;
  original_value: string;
  failure_kind: FailureKind | string;
  failure_reason: string;
}

export interface RunSummary {
  id: string;
  dataset_id: string;
  rules_total: number;
  rules_evaluated: number;
  rules_passed: number;
  rules_failed: number;
  records_evaluated: number;
  cell_evaluations: number;
  total_failures: number;
  pass_percentage: number;
  started_at: string;
  finished_at: string;
}

export interface RunListResponse {
  runs: RunSummary[];
}

export interface RunDetail {
  run: RunSummary;
  results: RuleResult[];
  failures: ValidationFailure[];
  failures_total: number;
  failures_returned: number;
}

export interface FailureFilters {
  column_index?: number;
  rule_id?: string;
  failure_kind?: string;
  search?: string;
  limit?: number;
  offset?: number;
}
