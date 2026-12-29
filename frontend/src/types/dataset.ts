export interface DatasetSummary {
  id: string;
  original_filename: string;
  file_format: 'csv' | 'xlsx' | string;
  worksheet_name: string | null;
  row_count: number;
  column_count: number;
  file_size_bytes: number;
  uploaded_at: string;
  encoding: string | null;
  delimiter: string | null;
}

export interface DatasetListResponse {
  datasets: DatasetSummary[];
}
