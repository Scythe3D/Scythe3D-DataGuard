import { describe, expect, it, vi } from 'vitest';
import {
  ApiError,
  anomalyExportUrl,
  createAnomalyConfig,
  createRule,
  getAnomalyRunDetail,
  getHealth,
  getLatestAnomalyRunDetail,
  getLatestRunDetail,
  runAnomalyDetection,
  runValidation,
  setAnomalyConfigEnabled,
  setRuleEnabled,
  uploadDataset,
  validationExportUrl,
} from './api';

function jsonResponse(status: number, body: unknown) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

describe('API client', () => {
  it('parses a successful health response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, { status: 'ok', service: 'DataGuard API', version: '0.1.0', database: 'sqlite' }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await expect(getHealth()).resolves.toEqual({
      status: 'ok',
      service: 'DataGuard API',
      version: '0.1.0',
      database: 'sqlite',
    });
    expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.objectContaining({ headers: { Accept: 'application/json' } }));
  });

  it('uploads a dataset as multipart form data', async () => {
    const dataset = {
      id: 'ds-1',
      original_filename: 'sample.csv',
      file_format: 'csv',
      worksheet_name: null,
      row_count: 4,
      column_count: 4,
      file_size_bytes: 107,
      uploaded_at: '2026-01-01T00:00:00Z',
      encoding: 'utf-8',
      delimiter: ',',
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(201, dataset));
    vi.stubGlobal('fetch', fetchMock);

    const file = new File(['id,name\n1,Ada\n'], 'sample.csv', { type: 'text/csv' });
    await expect(uploadDataset(file, 'Sheet1')).resolves.toEqual(dataset);

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/datasets');
    expect(options.method).toBe('POST');
    const formData = options.body as FormData;
    expect(formData.get('file')).toBe(file);
    expect(formData.get('sheet_name')).toBe('Sheet1');
  });

  it('surfaces structured API errors with status and payload', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(422, {
          detail: { code: 'worksheet_selection_required', message: 'Choose a worksheet.', sheets: ['A', 'B'] },
        }),
      ),
    );

    const file = new File(['x'], 'book.xlsx');
    const failure = await uploadDataset(file).catch((reason: unknown) => reason);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).status).toBe(422);
    expect((failure as ApiError).message).toBe('Choose a worksheet.');
    expect((failure as ApiError).payload).toEqual({
      code: 'worksheet_selection_required',
      message: 'Choose a worksheet.',
      sheets: ['A', 'B'],
    });
  });

  it('creates a validation rule with a JSON payload', async () => {
    const rule = {
      id: 'rule-1',
      dataset_id: 'ds-1',
      name: 'Age range',
      description: '',
      rule_type: 'numeric_range',
      column_index: 1,
      column_name: 'age',
      config: { min: 0, max: 120 },
      enabled: true,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(201, rule));
    vi.stubGlobal('fetch', fetchMock);

    await expect(
      createRule('ds-1', {
        name: 'Age range',
        description: '',
        rule_type: 'numeric_range',
        column_index: 1,
        config: { min: 0, max: 120 },
        enabled: true,
      }),
    ).resolves.toEqual(rule);

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/datasets/ds-1/rules');
    expect(options.method).toBe('POST');
    expect(JSON.parse(String(options.body))).toMatchObject({ rule_type: 'numeric_range', column_index: 1 });
  });

  it('runs validation and toggles rules', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(201, { run: { id: 'run-1' }, results: [], failures: [], failures_total: 0, failures_returned: 0 }))
      .mockResolvedValueOnce(jsonResponse(200, { id: 'rule-1', enabled: false }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(runValidation('ds-1')).resolves.toMatchObject({ run: { id: 'run-1' } });
    await expect(setRuleEnabled('ds-1', 'rule-1', false)).resolves.toMatchObject({ enabled: false });

    expect((fetchMock.mock.calls[0] as [string, RequestInit])[0]).toBe('/api/datasets/ds-1/validations');
    expect((fetchMock.mock.calls[0] as [string, RequestInit])[1].method).toBe('POST');
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[0]).toBe('/api/datasets/ds-1/rules/rule-1');
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[1].method).toBe('PATCH');
  });

  it('builds filtered latest-run queries and export URLs', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, { run: { id: 'run-9' }, results: [], failures: [], failures_total: 0, failures_returned: 0 }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await getLatestRunDetail('ds 1', {
      column_index: 2,
      rule_id: 'rule-1',
      failure_kind: 'missing',
      search: 'bad value',
      limit: 50,
    });

    const [url] = fetchMock.mock.calls[0] as [string];
    expect(url).toContain('/api/datasets/ds%201/validations/latest?');
    expect(url).toContain('column_index=2');
    expect(url).toContain('rule_id=rule-1');
    expect(url).toContain('failure_kind=missing');
    expect(url).toContain('search=bad+value');
    expect(url).toContain('limit=50');
    expect(validationExportUrl('ds-1', 'run-9')).toBe('/api/datasets/ds-1/validations/run-9/export');
  });

  it('creates an anomaly config and runs detection', async () => {
    const config = {
      id: 'cfg-1',
      dataset_id: 'ds-1',
      column_index: 0,
      column_name: 'amount',
      inferred_type: 'float',
      method: 'iqr',
      params: { multiplier: 1.5 },
      enabled: true,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(201, config))
      .mockResolvedValueOnce(
        jsonResponse(201, { run: { id: 'arun-1' }, notes: [], anomalies: [], anomalies_total: 0, anomalies_returned: 0 }),
      )
      .mockResolvedValueOnce(jsonResponse(200, { ...config, enabled: false }));
    vi.stubGlobal('fetch', fetchMock);

    await expect(
      createAnomalyConfig('ds-1', { column_index: 0, method: 'iqr', params: { multiplier: 1.5 }, enabled: true }),
    ).resolves.toEqual(config);
    await expect(runAnomalyDetection('ds-1')).resolves.toMatchObject({ run: { id: 'arun-1' } });
    await expect(setAnomalyConfigEnabled('ds-1', 'cfg-1', false)).resolves.toMatchObject({ enabled: false });

    expect((fetchMock.mock.calls[0] as [string, RequestInit])[0]).toBe('/api/datasets/ds-1/anomaly-configs');
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[0]).toBe('/api/datasets/ds-1/anomaly-runs');
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[1].method).toBe('POST');
    expect((fetchMock.mock.calls[2] as [string, RequestInit])[1].method).toBe('PATCH');
  });

  it('builds filtered anomaly run queries and export URLs', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(200, { run: { id: 'arun-9' }, notes: [], anomalies: [], anomalies_total: 0, anomalies_returned: 0 }),
    );
    vi.stubGlobal('fetch', fetchMock);

    await getLatestAnomalyRunDetail('ds 1', { column_index: 1, method: 'zscore', search: 'outlier', limit: 50 });
    await getAnomalyRunDetail('ds-1', 'arun-9', { method: 'frequency' });

    const [latestUrl] = fetchMock.mock.calls[0] as [string];
    expect(latestUrl).toContain('/api/datasets/ds%201/anomaly-runs/latest?');
    expect(latestUrl).toContain('column_index=1');
    expect(latestUrl).toContain('method=zscore');
    expect(latestUrl).toContain('search=outlier');
    expect(latestUrl).toContain('limit=50');
    expect((fetchMock.mock.calls[1] as [string])[0]).toBe('/api/datasets/ds-1/anomaly-runs/arun-9?method=frequency');
    expect(anomalyExportUrl('ds-1', 'arun-9')).toBe('/api/datasets/ds-1/anomaly-runs/arun-9/export');
  });
});
