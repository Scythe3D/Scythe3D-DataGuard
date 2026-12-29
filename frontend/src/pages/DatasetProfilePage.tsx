import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import ColumnDetailPanel from '../components/ColumnDetailPanel';
import ColumnProfileTable from '../components/ColumnProfileTable';
import EmptyState from '../components/EmptyState';
import MetricCard from '../components/MetricCard';
import {
  ApiError,
  datasetReportUrl,
  deleteDataset,
  getDatasetProfile,
  listRuns,
  listAnomalyRuns,
} from '../services/api';
import type { AnomalyRunSummary } from '../types/anomaly';
import type { DatasetProfile } from '../types/profile';
import type { RunSummary } from '../types/validation';
import { formatBytes, formatCount, formatDateTime, formatPercent } from '../hooks/formatters';

export default function DatasetProfilePage() {
  const { datasetId = '' } = useParams();
  const navigate = useNavigate();
  const [profile, setProfile] = useState<DatasetProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [validationRuns, setValidationRuns] = useState<RunSummary[]>([]);
  const [anomalyRuns, setAnomalyRuns] = useState<AnomalyRunSummary[]>([]);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [nextProfile, nextValidationRuns, nextAnomalyRuns] = await Promise.all([
        getDatasetProfile(datasetId),
        listRuns(datasetId).catch(() => [] as RunSummary[]),
        listAnomalyRuns(datasetId).catch(() => [] as AnomalyRunSummary[]),
      ]);
      setProfile(nextProfile);
      setValidationRuns(nextValidationRuns);
      setAnomalyRuns(nextAnomalyRuns);
      setSelectedIndex((current) => {
        if (current !== null && nextProfile.columns.some((column) => column.column_index === current)) {
          return current;
        }
        return nextProfile.columns[0]?.column_index ?? null;
      });
    } catch (reason) {
      setProfile(null);
      setError(reason instanceof ApiError ? reason.message : 'Unable to load dataset profile.');
    } finally {
      setLoading(false);
    }
  }, [datasetId]);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  const selectedColumn = useMemo(() => {
    if (!profile) return null;
    return profile.columns.find((column) => column.column_index === selectedIndex) ?? profile.columns[0] ?? null;
  }, [profile, selectedIndex]);

  const typeDistribution = useMemo(() => {
    if (!profile) return [];
    return [...profile.overview.type_distribution].sort((left, right) => right.count - left.count);
  }, [profile]);

  const missingSummary = useMemo(() => {
    if (!profile) return [];
    return [...profile.columns]
      .filter((column) => column.missing_count > 0)
      .sort((left, right) => right.missing_percentage - left.missing_percentage || right.missing_count - left.missing_count)
      .slice(0, 6);
  }, [profile]);

  async function handleDelete() {
    if (!profile || deleting) return;
    if (!window.confirm(`Delete "${profile.dataset.original_filename}" and its stored file?`)) return;
    setDeleting(true);
    try {
      await deleteDataset(profile.dataset.id);
      navigate('/datasets');
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Unable to delete dataset.');
      setDeleting(false);
    }
  }

  if (loading) {
    return <div className="page-stack"><div className="state-message">Building dataset profile…</div></div>;
  }

  if (error || !profile) {
    return (
      <div className="page-stack">
        <EmptyState title="Profile unavailable" message={error ?? 'The requested dataset could not be found.'} />
        <Link className="button-secondary inline-link" to="/datasets">Back to datasets</Link>
      </div>
    );
  }

  return (
    <div className="page-stack profile-page">
      <section className="profile-header">
        <div>
          <Link className="back-link" to="/datasets">← Datasets</Link>
          <div className="eyebrow">Dataset profile</div>
          <h1>{profile.dataset.original_filename}</h1>
          <p className="lede">
            {profile.dataset.file_format.toUpperCase()}
            {profile.dataset.worksheet_name ? ` · ${profile.dataset.worksheet_name}` : ''} · {formatBytes(profile.dataset.file_size_bytes)} ·{' '}
            {profile.dataset.encoding ?? 'encoding not detected'}{profile.dataset.delimiter ? ` · delimiter ${JSON.stringify(profile.dataset.delimiter)}` : ''}
          </p>
        </div>
        <div className="header-actions">
          <Link className="button-secondary inline-link" to={`/datasets/${profile.dataset.id}/quality`}>
            Data quality
          </Link>
          <Link className="button-secondary inline-link" to={`/datasets/${profile.dataset.id}/anomalies`}>
            Anomalies
          </Link>
          <a className="button-secondary inline-link" href={datasetReportUrl(profile.dataset.id)} download>
            Download report
          </a>
          <button type="button" className="button-danger" onClick={() => void handleDelete()} disabled={deleting}>
            {deleting ? 'Deleting…' : 'Delete dataset'}
          </button>
        </div>
      </section>

      <section className="metrics-grid" aria-label="Dataset overview">
        <MetricCard label="Rows" value={formatCount(profile.overview.row_count)} />
        <MetricCard label="Columns" value={formatCount(profile.overview.column_count)} />
        <MetricCard label="Memory" value={formatBytes(profile.overview.memory_usage_bytes)} />
        <MetricCard label="Duplicate rows" value={formatCount(profile.overview.duplicate_row_count)} />
        <MetricCard label="Missing cells" value={formatCount(profile.overview.missing_cell_count)} />
        <MetricCard label="Completeness" value={formatPercent(profile.overview.completeness_percentage)} detail="of all cells" />
      </section>

      <section className="panel" aria-labelledby="activity-title">
        <div className="panel-heading">
          <div>
            <div className="eyebrow">Analysis activity</div>
            <h2 id="activity-title">Recent runs</h2>
          </div>
          <span className="count-pill">
            {formatCount(validationRuns.length + anomalyRuns.length)} total
          </span>
        </div>
        {validationRuns.length === 0 && anomalyRuns.length === 0 ? (
          <p className="muted">
            No analyses yet. Run <Link to={`/datasets/${profile.dataset.id}/quality`}>validation rules</Link> or{' '}
            <Link to={`/datasets/${profile.dataset.id}/anomalies`}>anomaly detection</Link> to start building history.
          </p>
        ) : (
          <div className="activity-grid">
            <div className="activity-card">
              <div className="activity-card-heading">
                <strong>Validation</strong>
                <Link className="inline-link" to={`/datasets/${profile.dataset.id}/quality`}>Open workspace →</Link>
              </div>
              {validationRuns.length === 0 ? (
                <p className="muted">No validation runs yet.</p>
              ) : (
                <>
                  <p className="activity-summary">
                    Latest: {formatCount(validationRuns[0].rules_failed)} failed rule(s) ·{' '}
                    {formatCount(validationRuns[0].total_failures)} failure(s) ·{' '}
                    {formatPercent(validationRuns[0].pass_percentage)} pass · {formatDateTime(validationRuns[0].finished_at)}
                  </p>
                  <p className="activity-meta">{formatCount(validationRuns.length)} run(s) in history</p>
                </>
              )}
            </div>
            <div className="activity-card">
              <div className="activity-card-heading">
                <strong>Anomaly detection</strong>
                <Link className="inline-link" to={`/datasets/${profile.dataset.id}/anomalies`}>Open workspace →</Link>
              </div>
              {anomalyRuns.length === 0 ? (
                <p className="muted">No anomaly detection runs yet.</p>
              ) : (
                <>
                  <p className="activity-summary">
                    Latest: {formatCount(anomalyRuns[0].anomalies_found)} flagged ·{' '}
                    {formatCount(anomalyRuns[0].configs_run)} detector(s) · {formatDateTime(anomalyRuns[0].finished_at)}
                  </p>
                  <p className="activity-meta">{formatCount(anomalyRuns.length)} run(s) in history</p>
                </>
              )}
            </div>
          </div>
        )}
      </section>

      <div className="profile-grid">
        <section className="panel" aria-labelledby="columns-title">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">Structure</div>
              <h2 id="columns-title">Column profiles</h2>
            </div>
            <span className="count-pill">{formatCount(profile.columns.length)}</span>
          </div>
          <ColumnProfileTable columns={profile.columns} selectedIndex={selectedColumn?.column_index ?? null} onSelect={setSelectedIndex} />
        </section>

        <div className="profile-side">
          <section className="panel">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">Types</div>
                <h2>Data-type distribution</h2>
              </div>
            </div>
            <div className="distribution-list">
              {typeDistribution.map((item) => (
                <div className="distribution-row" key={item.inferred_type}>
                  <span className={`type-badge type-${item.inferred_type}`}>{item.inferred_type}</span>
                  <span className="distribution-track">
                    <span style={{ width: `${(item.count / profile.overview.column_count) * 100}%` }} />
                  </span>
                  <strong>{item.count}</strong>
                </div>
              ))}
            </div>
          </section>

          <section className="panel">
            <div className="panel-heading">
              <div>
                <div className="eyebrow">Missing data</div>
                <h2>Highest missing columns</h2>
              </div>
            </div>
            {missingSummary.length === 0 ? (
              <p className="muted">No missing values were detected.</p>
            ) : (
              <ol className="missing-list">
                {missingSummary.map((column) => (
                  <li key={column.column_index}>
                    <button type="button" className="cell-button" onClick={() => setSelectedIndex(column.column_index)}>
                      {column.name}
                    </button>
                    <span>{formatCount(column.missing_count)} · {formatPercent(column.missing_percentage)}</span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>

      {selectedColumn ? <ColumnDetailPanel column={selectedColumn} /> : null}
    </div>
  );
}
