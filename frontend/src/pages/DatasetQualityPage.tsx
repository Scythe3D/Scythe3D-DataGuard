import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import EmptyState from '../components/EmptyState';
import MetricCard from '../components/MetricCard';
import RuleForm from '../components/RuleForm';
import {
  ApiError,
  deleteRule,
  getDatasetProfile,
  getLatestRunDetail,
  getRunDetail,
  listRules,
  listRuns,
  runValidation,
  setRuleEnabled,
  validationExportUrl,
} from '../services/api';
import type { DatasetProfile } from '../types/profile';
import type { FailureKind, RunDetail, RunSummary, ValidationRule } from '../types/validation';
import { formatCount, formatDateTime, formatPercent } from '../hooks/formatters';

const RULE_TYPE_LABELS: Record<string, string> = {
  required: 'Required',
  unique: 'Unique',
  type: 'Data type',
  numeric_range: 'Numeric range',
  length: 'Length',
  allowed_values: 'Allowed values',
  pattern: 'Pattern',
  date_range: 'Date range',
  email: 'Email',
  whitespace: 'Whitespace',
};

const KIND_LABELS: Record<string, string> = {
  missing: 'Missing',
  duplicate: 'Duplicate',
  invalid: 'Invalid',
};

interface Filters {
  columnIndex: number | null;
  ruleId: string;
  kind: string;
  search: string;
}

const EMPTY_FILTERS: Filters = { columnIndex: null, ruleId: '', kind: '', search: '' };

export default function DatasetQualityPage() {
  const { datasetId = '' } = useParams();
  const [profile, setProfile] = useState<DatasetProfile | null>(null);
  const [rules, setRules] = useState<ValidationRule[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [activeRunId, setActiveRunId] = useState<string>('latest');
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [searchInput, setSearchInput] = useState('');
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formState, setFormState] = useState<{ open: boolean; rule: ValidationRule | null }>({ open: false, rule: null });

  const loadContext = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [nextProfile, nextRules, nextRuns] = await Promise.all([
        getDatasetProfile(datasetId),
        listRules(datasetId),
        listRuns(datasetId).catch(() => [] as RunSummary[]),
      ]);
      setProfile(nextProfile);
      setRules(nextRules);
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
        rule_id: filters.ruleId || undefined,
        failure_kind: filters.kind || undefined,
        search: filters.search || undefined,
        limit: 200,
      };
      const next =
        activeRunId === 'latest'
          ? await getLatestRunDetail(datasetId, apiFilters)
          : await getRunDetail(datasetId, activeRunId, apiFilters);
      setDetail(next);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 404) {
        setDetail(null);
      } else {
        setError(reason instanceof ApiError ? reason.message : 'Unable to load validation results.');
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

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      const result = await runValidation(datasetId);
      setDetail(result);
      setActiveRunId(result.run.id);
      setRuns(await listRuns(datasetId));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Validation run failed.');
    } finally {
      setRunning(false);
    }
  }

  async function handleToggle(rule: ValidationRule) {
    try {
      const updated = await setRuleEnabled(datasetId, rule.id, !rule.enabled);
      setRules((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to update rule.');
    }
  }

  async function handleDelete(rule: ValidationRule) {
    if (!window.confirm(`Delete rule "${rule.name}"?`)) return;
    try {
      await deleteRule(datasetId, rule.id);
      setRules((current) => current.filter((item) => item.id !== rule.id));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to delete rule.');
    }
  }

  function handleRuleSaved(saved: ValidationRule) {
    setRules((current) => {
      const index = current.findIndex((item) => item.id === saved.id);
      if (index === -1) return [...current, saved];
      const next = [...current];
      next[index] = saved;
      return next;
    });
    setFormState({ open: false, rule: null });
  }

  function applySearch() {
    setFilters((current) => ({ ...current, search: searchInput.trim() }));
  }

  if (loading) {
    return <div className="page-stack"><div className="state-message">Loading quality workspace…</div></div>;
  }

  if (error && !profile) {
    return (
      <div className="page-stack">
        <EmptyState title="Quality workspace unavailable" message={error} />
        <Link className="button-secondary inline-link" to={`/datasets/${datasetId}`}>Back to profile</Link>
      </div>
    );
  }

  if (!profile) return null;

  const run = detail?.run ?? null;

  return (
    <div className="page-stack">
      <section className="profile-header">
        <div>
          <Link className="back-link" to={`/datasets/${datasetId}`}>← {profile.dataset.original_filename}</Link>
          <div className="eyebrow">Data quality</div>
          <h1>Validation rules</h1>
          <p className="lede">
            Define column rules, execute them locally, and inspect exactly which records failed and why.
          </p>
        </div>
        <div className="header-actions">
          <Link className="button-secondary inline-link" to={`/datasets/${datasetId}/anomalies`}>
            Anomalies
          </Link>
          {run ? (
            <a className="button-secondary inline-link" href={validationExportUrl(datasetId, run.id)} download>
              Export CSV
            </a>
          ) : null}
          <button type="button" className="button-primary" onClick={() => void handleRun()} disabled={running || rules.length === 0}>
            {running ? 'Running…' : 'Run validation'}
          </button>
        </div>
      </section>

      {error ? <div className="inline-error" role="alert">{error}</div> : null}

      <section className="panel" aria-labelledby="rules-title">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Rules</div>
            <h2 id="rules-title">Validation rules</h2>
          </div>
          <div className="panel-actions">
            <span className="count-pill">{formatCount(rules.length)}</span>
            <button
              type="button"
              className="button-secondary"
              onClick={() => setFormState({ open: !formState.open, rule: formState.open ? null : formState.rule })}
            >
              {formState.open ? 'Close form' : 'New rule'}
            </button>
          </div>
        </div>

        {formState.open ? (
          <RuleForm
            datasetId={datasetId}
            columns={columns}
            rule={formState.rule}
            onSaved={handleRuleSaved}
            onCancel={() => setFormState({ open: false, rule: null })}
          />
        ) : null}

        {rules.length === 0 && !formState.open ? (
          <EmptyState
            title="No validation rules yet"
            message="Create a rule above — for example, require emails to be present or keep ages within a range — then run validation."
          />
        ) : null}

        {rules.length > 0 ? (
          <div className="rule-list">
            {rules.map((rule) => (
              <article className={`rule-row ${rule.enabled ? '' : 'rule-disabled'}`} key={rule.id}>
                <div className="rule-main">
                  <div className="rule-title-line">
                    <strong>{rule.name}</strong>
                    <span className="type-badge">{RULE_TYPE_LABELS[rule.rule_type] ?? rule.rule_type}</span>
                    {!rule.enabled ? <span className="type-badge type-unknown">disabled</span> : null}
                  </div>
                  <span className="dataset-meta">
                    {rule.column_name ?? `Column ${rule.column_index + 1}`}
                    {rule.description ? ` · ${rule.description}` : ''}
                  </span>
                </div>
                <div className="rule-actions">
                  <button type="button" className="button-ghost" onClick={() => handleToggle(rule)}>
                    {rule.enabled ? 'Disable' : 'Enable'}
                  </button>
                  <button
                    type="button"
                    className="button-ghost"
                    onClick={() => setFormState({ open: true, rule })}
                  >
                    Edit
                  </button>
                  <button type="button" className="button-danger" onClick={() => void handleDelete(rule)}>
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
          <section className="metrics-grid" aria-label="Quality overview">
            <MetricCard label="Total rules" value={formatCount(run.rules_total)} detail={`${formatCount(run.rules_evaluated)} evaluated`} />
            <MetricCard label="Rules passed" value={formatCount(run.rules_passed)} />
            <MetricCard label="Rules failed" value={formatCount(run.rules_failed)} />
            <MetricCard label="Records evaluated" value={formatCount(run.records_evaluated)} />
            <MetricCard label="Validation failures" value={formatCount(run.total_failures)} />
            <MetricCard label="Overall pass" value={formatPercent(run.pass_percentage)} detail="of rule evaluations" />
          </section>

          <section className="panel" aria-labelledby="results-title">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">Results</div>
                <h2 id="results-title">Rule results</h2>
              </div>
              <div className="panel-actions">
                <label className="field-inline">
                  <span>Run</span>
                  <select value={activeRunId} onChange={(event) => setActiveRunId(event.target.value)}>
                    <option value="latest">Latest run</option>
                    {runs.map((item) => (
                      <option key={item.id} value={item.id}>
                        {formatDateTime(item.started_at)} · {formatCount(item.total_failures)} failures
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </div>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Rule</th>
                    <th scope="col">Column</th>
                    <th scope="col" className="numeric">Evaluated</th>
                    <th scope="col" className="numeric">Passed</th>
                    <th scope="col" className="numeric">Failed</th>
                    <th scope="col" className="numeric">Pass %</th>
                  </tr>
                </thead>
                <tbody>
                  {detail?.results.map((result) => (
                    <tr key={result.rule_id}>
                      <td>
                        <strong>{result.rule_name}</strong>
                        <span className="cell-subtitle">{RULE_TYPE_LABELS[result.rule_type] ?? result.rule_type}</span>
                      </td>
                      <td>{result.column_name}</td>
                      <td className="numeric">{formatCount(result.records_evaluated)}</td>
                      <td className="numeric">{formatCount(result.passing_records)}</td>
                      <td className="numeric">{formatCount(result.failing_records)}</td>
                      <td className="numeric">{formatPercent(result.pass_percentage)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel" aria-labelledby="failures-title">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">Failures</div>
                <h2 id="failures-title">Failed records</h2>
              </div>
              <span className="count-pill">{formatCount(detail?.failures_total ?? 0)}</span>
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
                <span>Rule</span>
                <select
                  value={filters.ruleId}
                  onChange={(event) => setFilters((current) => ({ ...current, ruleId: event.target.value }))}
                >
                  <option value="">All rules</option>
                  {detail?.results.map((result) => (
                    <option key={result.rule_id} value={result.rule_id}>
                      {result.rule_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field-inline">
                <span>Kind</span>
                <select
                  value={filters.kind}
                  onChange={(event) => setFilters((current) => ({ ...current, kind: event.target.value as FailureKind | '' }))}
                >
                  <option value="">All kinds</option>
                  <option value="missing">Missing</option>
                  <option value="duplicate">Duplicate</option>
                  <option value="invalid">Invalid</option>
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
                  placeholder="Value, reason, column, or rule"
                />
              </label>
              <button type="button" className="button-secondary" onClick={applySearch}>
                Apply
              </button>
            </div>

            {detailLoading ? <div className="state-message">Loading failures…</div> : null}
            {!detailLoading && (detail?.failures.length ?? 0) === 0 ? (
              <EmptyState
                title={run.total_failures === 0 ? 'No failures' : 'No matching failures'}
                message={
                  run.total_failures === 0
                    ? 'Every enabled rule passed for all evaluated records.'
                    : 'Adjust the filters to see other failures.'
                }
              />
            ) : null}
            {!detailLoading && (detail?.failures.length ?? 0) > 0 ? (
              <>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col" className="numeric">Row</th>
                        <th scope="col">Column</th>
                        <th scope="col">Rule</th>
                        <th scope="col">Kind</th>
                        <th scope="col">Original value</th>
                        <th scope="col">Failure reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail?.failures.map((failure) => (
                        <tr key={failure.id}>
                          <td className="numeric">{failure.row_number}</td>
                          <td>{failure.column_name}</td>
                          <td>{failure.rule_name}</td>
                          <td><span className={`type-badge kind-${failure.failure_kind}`}>{KIND_LABELS[failure.failure_kind] ?? failure.failure_kind}</span></td>
                          <td className="failure-value">{failure.original_value === '' ? '(empty)' : failure.original_value}</td>
                          <td className="failure-reason">{failure.failure_reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="helper-text">
                  Showing {formatCount(detail?.failures_returned ?? 0)} of {formatCount(detail?.failures_total ?? 0)} failures.
                </p>
              </>
            ) : null}
          </section>
        </>
      ) : null}

      {!detailLoading && !detail && rules.length > 0 ? (
        <EmptyState
          title="No validation runs yet"
          message="Run validation to evaluate the enabled rules against this dataset."
        />
      ) : null}
    </div>
  );
}
