import type { DatasetSummary } from './dataset';

export interface TypeDistribution {
  inferred_type: string;
  count: number;
}

export interface DatasetOverview {
  row_count: number;
  column_count: number;
  memory_usage_bytes: number;
  duplicate_row_count: number;
  missing_cell_count: number;
  completeness_percentage: number;
  type_distribution: TypeDistribution[];
}

export interface TopValue {
  value: string;
  count: number;
  percentage: number;
}

export interface NumericStats {
  minimum: number | null;
  maximum: number | null;
  mean: number | null;
  median: number | null;
  stddev: number | null;
  q1: number | null;
  q2: number | null;
  q3: number | null;
}

export interface TextStats {
  top_values: TopValue[];
  distinct_count: number;
}

export interface DateStats {
  earliest: string | null;
  latest: string | null;
  invalid_date_count: number;
}

export interface ColumnProfile {
  column_index: number;
  name: string;
  inferred_type: string;
  non_null_count: number;
  missing_count: number;
  missing_percentage: number;
  unique_count: number;
  duplicate_value_count: number;
  empty_value_count: number;
  whitespace_only_count: number;
  numeric_stats: NumericStats | null;
  text_stats: TextStats | null;
  date_stats: DateStats | null;
}

export interface DatasetProfile {
  dataset: DatasetSummary;
  overview: DatasetOverview;
  columns: ColumnProfile[];
}
