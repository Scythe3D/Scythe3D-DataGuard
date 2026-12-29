import type { ColumnProfile } from '../types/profile';
import { formatCount, formatNullableNumber, formatPercent } from '../hooks/formatters';

interface ColumnDetailPanelProps {
  column: ColumnProfile;
}

export default function ColumnDetailPanel({ column }: ColumnDetailPanelProps) {
  return (
    <aside className="panel detail-panel" aria-label={`Details for ${column.name}`}>
      <div className="panel-heading">
        <div>
          <div className="eyebrow">Column {column.column_index + 1}</div>
          <h2>{column.name}</h2>
        </div>
        <span className={`type-badge type-${column.inferred_type}`}>{column.inferred_type}</span>
      </div>

      <div className="detail-grid">
        <div><span>Non-null</span><strong>{formatCount(column.non_null_count)}</strong></div>
        <div><span>Missing</span><strong>{formatCount(column.missing_count)} ({formatPercent(column.missing_percentage)})</strong></div>
        <div><span>Empty values</span><strong>{formatCount(column.empty_value_count)}</strong></div>
        <div><span>Whitespace-only</span><strong>{formatCount(column.whitespace_only_count)}</strong></div>
        <div><span>Unique values</span><strong>{formatCount(column.unique_count)}</strong></div>
        <div><span>Duplicate values</span><strong>{formatCount(column.duplicate_value_count)}</strong></div>
      </div>

      {column.numeric_stats ? (
        <section className="detail-section">
          <h3>Numeric profile</h3>
          <div className="stats-grid">
            <Stat label="Minimum" value={formatNullableNumber(column.numeric_stats.minimum)} />
            <Stat label="Maximum" value={formatNullableNumber(column.numeric_stats.maximum)} />
            <Stat label="Mean" value={formatNullableNumber(column.numeric_stats.mean)} />
            <Stat label="Median" value={formatNullableNumber(column.numeric_stats.median)} />
            <Stat label="Std dev" value={formatNullableNumber(column.numeric_stats.stddev)} />
            <Stat label="Q1 / Q2 / Q3" value={`${formatNullableNumber(column.numeric_stats.q1)} / ${formatNullableNumber(column.numeric_stats.q2)} / ${formatNullableNumber(column.numeric_stats.q3)}`} />
          </div>
        </section>
      ) : null}

      {column.text_stats ? (
        <section className="detail-section">
          <h3>Frequent values</h3>
          {column.text_stats.top_values.length === 0 ? (
            <p className="muted">No non-empty values were found.</p>
          ) : (
            <ol className="top-values">
              {column.text_stats.top_values.map((item) => (
                <li key={`${item.value}-${item.count}`}>
                  <span className="top-value-name">{item.value || '(empty)'}</span>
                  <span>{formatCount(item.count)} · {formatPercent(item.percentage)}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      ) : null}

      {column.date_stats ? (
        <section className="detail-section">
          <h3>Date profile</h3>
          <div className="stats-grid">
            <Stat label="Earliest" value={column.date_stats.earliest ?? '—'} />
            <Stat label="Latest" value={column.date_stats.latest ?? '—'} />
            <Stat label="Invalid dates" value={formatCount(column.date_stats.invalid_date_count)} />
          </div>
        </section>
      ) : null}

      {column.inferred_type === 'mixed' ? (
        <p className="muted">Mixed types were detected, so type-specific statistics are not calculated for this column.</p>
      ) : null}
    </aside>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
