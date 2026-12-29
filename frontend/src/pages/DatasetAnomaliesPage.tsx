import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import AnomalyChart from '../components/AnomalyChart';
import AnomalyConfigForm from '../components/AnomalyConfigForm';
import EmptyState from '../components/EmptyState';
import MetricCard from '../components/MetricCard';
import {
  ApiError,
  anomalyExportUrl,
  deleteAnomalyConfig,
  deleteAnomalyRun,
  getAnomalyRunDetail,
  getDatasetProfile,
  getLatestAnomalyRunDetail,
  listAnomalyConfigs,
  listAnomalyMethods,
  listAnomalyRuns,
  runAnomalyDetection,
  setAnomalyConfigEnabled,
} from '../services/api';
import type { AnomalyConfig, AnomalyRunDetail, AnomalyRunSummary, MethodDescriptor } from '../types/anomaly';
import type { DatasetProfile } from '../types/profile';
import { formatCount, formatDateTime } from '../hooks/formatters';

const METHOD_LABELS: Record<string, string> = {
  iqr: 'IQR outlier',
  zscore: 'Z-score',
  modified_zscore: 'Modified Z-score',
  frequency: 'Rare category',
  date_anomaly: 'Date anomaly',
};

const NUMERIC_TYPES = new Set(['integer', 'float']);

interface Filters {
  columnIndex: number | null;
  method: string;
  search: string;
}

const EMPTY_FILTERS: Filters = { columnIndex: null, method: '', search: '' };

export default function DatasetAnomaliesPage() {
  const { datasetId = '' } = useParams();
  const [profile, setProfile] = useState<DatasetProfile | null>(null);
  const [configs, setConfigs] = useState<AnomalyConfig[]>([]);
  const [methods, setMethods] = useState<MethodDescriptor[]>([]);
  const [runs, setRuns] = useState<AnomalyRunSummary[]>([]);
  const [detail, setDetail] = useState<AnomalyRunDetail | null>(null);
  const [activeRunId, setActiveRunId] = useState<string>('latest');
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [searchInput, setSearchInput] = useState('');
  const [chartColumn, setChartColumn] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formState, setFormState] = useState<{ open: boolean; config: AnomalyConfig | null }>({
    open: false,
    config: null,
  });

  const loadContext = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [nextProfile, nextConfigs, nextMethods, nextRuns] = await Promise.all([
        getDatasetProfile(datasetId),
        listAnomalyConfigs(datasetId),
        listAnomalyMethods(datasetId),
        listAnomalyRuns(datasetId).catch(() => [] as AnomalyRunSummary[]),
      ]);
      setProfile(nextProfile);
      setConfigs(nextConfigs);
      setMethods(nextMethods);
      setRuns(nextRuns);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to load dataset.');
    } finally {
      setLoading(false);
    }
  }, [datasetId]);

  const loadDetail = useCallback(async () => {
    setDetailLoading(true);
    try {
      const apiFilters = {
        column_index: filters.columnIndex ?? undefined,
        method: filters.method || undefined,
        search: filters.search || undefined,
        limit: 500,
      };
      const next =
        activeRunId === 'latest'
          ? await getLatestAnomalyRunDetail(datasetId, apiFilters)
          : await getAnomalyRunDetail(datasetId, activeRunId, apiFilters);
      setDetail(next);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 404) {
        setDetail(null);
      } else {
        setError(reason instanceof ApiError ? reason.message : 'Unable to load anomaly results.');
      }
    } finally {
      setDetailLoading(false);
    }
  }, [datasetId, activeRunId, filters]);

  useEffect(() => {
    void loadContext();
  }, [loadContext]);

  useEffect(() => {
    if (!loading) void loadDetail();
  }, [loading, loadDetail]);

  const columns = useMemo(() => profile?.columns ?? [], [profile]);
  const numericColumns = useMemo(
    () => columns.filter((column) => NUMERIC_TYPES.has(column.inferred_type)),
    [columns],
  );
  const run = detail?.run ?? null;

  const chartAnomalies = useMemo(() => {
    if (chartColumn === null || !detail) return [];
    return detail.anomalies.filter((item) => item.column_index === chartColumn);
  }, [detail, chartColumn]);

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      const result = await runAnomalyDetection(datasetId);
      setDetail(result);
      setActiveRunId(result.run.id);
      setRuns(await listAnomalyRuns(datasetId));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Anomaly detection failed.');
    } finally {
      setRunning(false);
    }
  }

  async function handleToggle(config: AnomalyConfig) {
    try {
      const updated = await setAnomalyConfigEnabled(datasetId, config.id, !config.enabled);
      setConfigs((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to update configuration.');
    }
  }

  async function handleDeleteConfig(config: AnomalyConfig) {
    if (!window.confirm('Delete this detection configuration?')) return;
    try {
      await deleteAnomalyConfig(datasetId, config.id);
      setConfigs((current) => current.filter((item) => item.id !== config.id));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to delete configuration.');
    }
  }

  async function handleDeleteRun() {
    if (!run) return;
    if (!window.confirm('Delete this detection run and its results?')) return;
    try {
      await deleteAnomalyRun(datasetId, run.id);
      setDetail(null);
      setRuns(await listAnomalyRuns(datasetId));
      if (activeRunId === run.id) setActiveRunId('latest');
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to delete run.');
    }
  }

  function handleConfigSaved(saved: AnomalyConfig) {
    setConfigs((current) => {
      const index = current.findIndex((item) => item.id === saved.id);
      if (index === -1) return [...current, saved];
      const next = [...current];
      next[index] = saved;
      return next;
    });
    setFormState({ open: false, config: null });
  }

  function applySearch() {
    setFilters((current) => ({ ...current, search: searchInput.trim() }));
  }

  if (loading) {
    return <div className="page-stack"><div className="state-message">Loading anomaly workspace…</div></div>;
  }

  if (error && !profile) {
    return (
      <div className="page-stack">
        <EmptyState title="Anomaly workspace unavailable" message={error} />
        <Link className="button-secondary inline-link" to={`/datasets/${datasetId}`}>Back to profile</Link>
      </div>
    );
  }

  if (!profile) return null;

  const enabledCount = configs.filter((item) => item.enabled).length;

  return (
    <div className="page-stack">
      <section className="profile-header">
        <div>
          <Link className="back-link" to={`/datasets/${datasetId}`}>← {profile.dataset.original_filename}</Link>
          <div className="eyebrow">Anomaly detection</div>
          <h1>Statistical anomalies</h1>
          <p className="lede">
            Flag statistically unusual values per column. Anomalies are observations worth reviewing —
            they are not proof of incorrect data.
          </p>
        </div>
        <div className="header-actions">
          <Link className="button-secondary inline-link" to={`/datasets/${datasetId}/quality`}>Data quality</Link>
          {run ? (
            <a className="button-secondary inline-link" href={anomalyExportUrl(datasetId, run.id)} download>
              Export CSV
            </a>
          ) : null}
          <button
            type="button"
            className="button-primary"
            onClick={() => void handleRun()}
            disabled={running || enabledCount === 0}
          >
            {running ? 'Running…' : 'Run detection'}
          </button>
        </div>
      </section>

      {error ? <div className="inline-error" role="alert">{error}</div> : null}

      <section className="panel" aria-labelledby="configs-title">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Detectors</div>
            <h2 id="configs-title">Detection configurations</h2>
          </div>
          <div className="panel-actions">
            <span className="count-pill">{formatCount(configs.length)}</span>
            <button
              type="button"
              className="button-secondary"
              onClick={() => setFormState({ open: !formState.open, config: formState.open ? null : formState.config })}
            >
              {formState.open ? 'Close form' : 'New detection'}
            </button>
          </div>
        </div>

        {formState.open ? (
          <AnomalyConfigForm
            datasetId={datasetId}
            columns={columns}
            methods={methods}
            config={formState.config}
            onSaved={handleConfigSaved}
            onCancel={() => setFormState({ open: false, config: null })}
          />
        ) : null}

        {configs.length === 0 && !formState.open ? (
          <EmptyState
            title="No detectors configured"
            message="Add a detection method for a column above — for example IQR on a numeric column — then run detection."
          />
        ) : null}

        {configs.length > 0 ? (
          <div className="rule-list">
            {configs.map((config) => (
              <article className={`rule-row ${config.enabled ? '' : 'rule-disabled'}`} key={config.id}>
                <div className="rule-main">
                  <div className="rule-title-line">
                    <strong>{config.column_name ?? `Column ${config.column_index + 1}`}</strong>
                    <span className="type-badge">{METHOD_LABELS[config.method] ?? config.method}</span>
                    <span className="type-badge type-unknown">{config.inferred_type ?? 'unknown'}</span>
                    {!config.enabled ? <span className="type-badge type-unknown">disabled</span> : null}
                  </div>
                  <span className="dataset-meta">
                    {summarizeParams(config.method, config.params)}
                  </span>
                </div>
                <div className="rule-actions">
                  <button type="button" className="button-ghost" onClick={() => void handleToggle(config)}>
                    {config.enabled ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    type="button"
                    className="button-ghost"
                    onClick={() => setFormState({ open: true, config })}
                  >
                    Edit
                  </button>
                  <button type="button" className="button-danger" onClick={() => void handleDeleteConfig(config)}>
                    Delete
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </section>

      {run ? (
        <>
          <section className="metrics-grid" aria-label="Anomaly summary">
            <MetricCard label="Detectors run" value={formatCount(run.configs_run)} detail={`${formatCount(run.columns_analyzed)} columns`} />
            <MetricCard label="Records evaluated" value={formatCount(run.records_evaluated)} />
            <MetricCard label="Anomalies found" value={formatCount(run.anomalies_found)} />
            <MetricCard
              label="Completed"
              value={formatCount((detail?.notes ?? []).filter((note) => note.status !== 'skipped').length)}
            />
            <MetricCard
              label="Skipped"
              value={formatCount((detail?.notes ?? []).filter((note) => note.status === 'skipped').length)}
            />
            <MetricCard label="Finished" value={formatDateTime(run.finished_at)} />
          </section>

          {(detail?.notes.length ?? 0) > 0 ? (
            <section className="panel" aria-labelledby="notes-title">
              <div className="panel-heading">
                <div>
                  <div className="eyebrow">Method notes</div>
                  <h2 id="notes-title">Detection notes</h2>
                </div>
              </div>
              <ul className="note-list">
                {detail?.notes.map((note) => (
                  <li key={note.config_id} className={note.status === 'skipped' ? 'note-skipped' : 'note-completed'}>
                    <strong>{note.column_name}</strong> · {METHOD_LABELS[note.method] ?? note.method}
                    {note.status === 'skipped' ? ' — skipped' : ` — ${formatCount(note.anomalies)} flagged`}
                    {note.note ? <span className="note-text">{note.note}</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {numericColumns.length > 0 && run.anomalies_found > 0 ? (
            <section className="panel" aria-labelledby="chart-title">
              <div className="panel-heading">
                <div>
                  <div className="eyebrow">Visualization</div>
                  <h2 id="chart-title">Distribution</h2>
                </div>
                <div className="panel-actions">
                  <label className="field-inline">
                    <span>Column</span>
                    <select
                      value={chartColumn ?? numericColumns[0].column_index}
                      onChange={(event) => setChartColumn(Number(event.target.value))}
                    >
                      {numericColumns.map((column) => (
                        <option key={column.column_index} value={column.column_index}>
                          {column.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>
              <AnomalyChart
                datasetId={datasetId}
                columnIndex={chartColumn ?? numericColumns[0].column_index}
                columnName={
                  columns.find((column) => column.column_index === (chartColumn ?? numericColumns[0].column_index))
                    ?.name ?? 'Column'
                }
                anomalies={chartAnomalies}
              />
            </section>
          ) : null}

          <section className="panel" aria-labelledby="results-title">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">Results</div>
                <h2 id="results-title">Flagged observations</h2>
              </div>
              <div className="panel-actions">
                <label className="field-inline">
                  <span>Run</span>
                  <select value={activeRunId} onChange={(event) => setActiveRunId(event.target.value)}>
                    <option value="latest">Latest run</option>
                    {runs.map((item) => (
                      <option key={item.id} value={item.id}>
                        {formatDateTime(item.started_at)} · {formatCount(item.anomalies_found)} anomalies
                      </option>
                    ))}
                  </select>
                </label>
                {activeRunId !== 'latest' ? (
                  <button type="button" className="button-ghost" onClick={() => void handleDeleteRun()}>
                    Delete run
                  </button>
                ) : null}
              </div>
            </div>

            <div className="filters-row">
              <label className="field-inline">
                <span>Column</span>
                <select
                  value={filters.columnIndex ?? ''}
                  onChange={(event) =>
                    setFilters((current) => ({
                      ...current,
                      columnIndex: event.target.value === '' ? null : Number(event.target.value),
                    }))
                  }
                >
                  <option value="">All columns</option>
                  {columns.map((column) => (
                    <option key={column.column_index} value={column.column_index}>
                      {column.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-inline">
                <span>Method</span>
                <select
                  value={filters.method}
                  onChange={(event) => setFilters((current) => ({ ...current, method: event.target.value }))}
                >
                  <option value="">All methods</option>
                  {methods.map((method) => (
                    <option key={method.method} value={method.method}>
                      {method.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-inline field-search">
                <span>Search</span>
                <input
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') applySearch();
                  }}
                  placeholder="Value, explanation, column"
                />
              </label>
              <button type="button" className="button-secondary" onClick={applySearch}>
                Apply
              </button>
            </div>

            {detailLoading ? <div className="state-message">Loading results…</div> : null}
            {!detailLoading && (detail?.anomalies.length ?? 0) === 0 ? (
              <EmptyState
                title={run.anomalies_found === 0 ? 'No anomalies found' : 'No matching anomalies'}
                message={
                  run.anomalies_found === 0
                    ? 'No configured detector flagged any values in this run.'
                    : 'Adjust the filters to see other flagged observations.'
                }
              />
            ) : null}
            {!detailLoading && (detail?.anomalies.length ?? 0) > 0 ? (
              <>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col" className="numeric">Row</th>
                        <th scope="col">Column</th>
                        <th scope="col">Method</th>
                        <th scope="col">Original value</th>
                        <th scope="col">Observed</th>
                        <th scope="col">Expected</th>
                        <th scope="col">Explanation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail?.anomalies.map((item) => (
                        <tr key={item.id}>
                          <td className="numeric">{item.row_number}</td>
                          <td>{item.column_name}</td>
                          <td><span className="type-badge">{METHOD_LABELS[item.method] ?? item.method}</span></td>
                          <td className="failure-value">{item.original_value === '' ? '(empty)' : item.original_value}</td>
                          <td>{item.observed_value}</td>
                          <td>{item.expected}</td>
                          <td className="failure-reason">{item.explanation}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="helper-text">
                  Showing {formatCount(detail?.anomalies_returned ?? 0)} of {formatCount(detail?.anomalies_total ?? 0)} flagged observations.
                </p>
              </>
            ) : null}
          </section>
        </>
      ) : null}

      {!detailLoading && !detail && configs.length > 0 ? (
        <EmptyState
          title="No detection runs yet"
          message="Run detection to evaluate the enabled configurations against this dataset."
        />
      ) : null}
    </div>
  );
}

function summarizeParams(method: string, params: Record<string, unknown>): string {
  const parts: string[] = [];
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') continue;
    parts.push(`${key.replace(/_/g, ' ')}: ${value}`);
  }
  return parts.length > 0 ? parts.join(' · ') : METHOD_LABELS[method] ?? method;
}
