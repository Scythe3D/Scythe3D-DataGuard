import { useMemo, useState, type FormEvent } from 'react';
import { ApiError, createAnomalyConfig, updateAnomalyConfig } from '../services/api';
import type { ColumnProfile } from '../types/profile';
import type { AnomalyConfig, AnomalyConfigPayload, MethodDescriptor } from '../types/anomaly';

interface AnomalyConfigFormProps {
  datasetId: string;
  columns: ColumnProfile[];
  methods: MethodDescriptor[];
  config: AnomalyConfig | null;
  onSaved: (config: AnomalyConfig) => void;
  onCancel: () => void;
}

export default function AnomalyConfigForm({
  datasetId,
  columns,
  methods,
  config,
  onSaved,
  onCancel,
}: AnomalyConfigFormProps) {
  const [columnIndex, setColumnIndex] = useState<number>(config?.column_index ?? columns[0]?.column_index ?? 0);
  const [method, setMethod] = useState<string>(config?.method ?? '');
  const [enabled, setEnabled] = useState(config?.enabled ?? true);
  const [paramValues, setParamValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(config?.params ?? {}).map(([key, value]) => [key, value === null ? '' : String(value)]),
    ),
  );
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const selectedColumn = columns.find((column) => column.column_index === columnIndex) ?? columns[0];
  const compatible = useMemo(
    () => methods.filter((item) => selectedColumn && item.applicable_types.includes(selectedColumn.inferred_type)),
    [methods, selectedColumn],
  );
  const activeMethod = method || compatible[0]?.method || '';
  const descriptor = methods.find((item) => item.method === activeMethod) ?? null;

  function handleColumnChange(index: number) {
    setColumnIndex(index);
    const column = columns.find((item) => item.column_index === index);
    const first = methods.find((item) => column && item.applicable_types.includes(column.inferred_type));
    if (first) setMethod(first.method);
    setParamValues({});
  }

  function buildParams(): Record<string, unknown> | null {
    if (!descriptor) return {};
    const params: Record<string, unknown> = {};
    for (const param of descriptor.params) {
      const raw = (paramValues[param.name] ?? '').trim();
      if (raw === '') {
        if (param.default !== null && param.default !== undefined) {
          params[param.name] = param.default;
        } else if (param.kind === 'date') {
          params[param.name] = null;
        }
        continue;
      }
      if (param.kind === 'number' || param.kind === 'integer') {
        const parsed = Number(raw);
        if (!Number.isFinite(parsed)) return null;
        params[param.name] = param.kind === 'integer' ? Math.trunc(parsed) : parsed;
      } else {
        params[param.name] = raw;
      }
    }
    return params;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!activeMethod) {
      setError('Select a detection method.');
      return;
    }
    const params = buildParams();
    if (params === null) {
      setError('Threshold values must be valid numbers.');
      return;
    }
    const payload: AnomalyConfigPayload = { column_index: columnIndex, method: activeMethod, params, enabled };
    setSaving(true);
    setError(null);
    try {
      const saved = config
        ? await updateAnomalyConfig(datasetId, config.id, payload)
        : await createAnomalyConfig(datasetId, payload);
      onSaved(saved);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Could not save the configuration.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="rule-form" onSubmit={handleSubmit}>
      <div className="rule-form-grid">
        <label className="field">
          <span>Column</span>
          <select
            value={columnIndex}
            onChange={(event) => handleColumnChange(Number(event.target.value))}
          >
            {columns.map((column) => (
              <option key={column.column_index} value={column.column_index}>
                {column.name} ({column.inferred_type})
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Detection method</span>
          <select value={activeMethod} onChange={(event) => { setMethod(event.target.value); setParamValues({}); }}>
            {compatible.length === 0 ? <option value="">No compatible methods</option> : null}
            {compatible.map((item) => (
              <option key={item.method} value={item.method}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {descriptor ? (
        <div className="rule-form-grid rule-form-params">
          {descriptor.params.map((param) => (
            <label className="field" key={param.name}>
              <span>
                {param.label}
                {param.default !== null && param.default !== undefined ? ` (default ${param.default})` : ''}
              </span>
              {param.kind === 'date' ? (
                <input
                  type="date"
                  value={paramValues[param.name] ?? ''}
                  onChange={(event) =>
                    setParamValues((current) => ({ ...current, [param.name]: event.target.value }))
                  }
                />
              ) : (
                <input
                  value={paramValues[param.name] ?? ''}
                  onChange={(event) =>
                    setParamValues((current) => ({ ...current, [param.name]: event.target.value }))
                  }
                  inputMode={param.kind === 'integer' ? 'numeric' : 'decimal'}
                  placeholder={param.default !== null && param.default !== undefined ? String(param.default) : 'Optional'}
                />
              )}
            </label>
          ))}
        </div>
      ) : null}

      {descriptor ? (
        <>
          <p className="helper-text">{descriptor.description}</p>
          <p className="helper-text limitation-text">Limitation: {descriptor.limitation}</p>
        </>
      ) : null}
      {selectedColumn && compatible.length === 0 ? (
        <p className="helper-text">No statistical methods apply to a “{selectedColumn.inferred_type}” column.</p>
      ) : null}

      {error ? <div className="inline-error" role="alert">{error}</div> : null}

      <div className="upload-actions">
        <button type="submit" className="button-primary" disabled={saving || !activeMethod || compatible.length === 0}>
          {saving ? 'Saving…' : config ? 'Save changes' : 'Add detection'}
        </button>
        <button type="button" className="button-ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <label className="enabled-toggle">
          <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
          Enabled
        </label>
      </div>
    </form>
  );
}
