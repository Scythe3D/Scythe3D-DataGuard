"""Self-contained HTML quality report generation.

The report is a single downloadable .html file — no external assets, no
JavaScript dependencies — so it can be archived or printed to PDF by the
user's browser without any server or network access.
"""

import html
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.dataset import Dataset
from app.schemas.datasets import DatasetProfile
from app.services.anomalies import AnomalyService
from app.services.anomaly_methods import METHOD_SPECS
from app.services.datasets import DatasetService
from app.services.errors import (
    AnomalyRunNotFoundError,
    DatasetNotFoundError,
    ValidationRunNotFoundError,
)
from app.services.profiling import DatasetProfiler
from app.services.validation import ValidationEngine

_REPORT_ROW_LIMIT = 500

_CSS = """
body { font-family: 'Segoe UI', system-ui, sans-serif; color: #1c2430; margin: 32px; line-height: 1.5; }
h1 { font-size: 1.6rem; margin-bottom: 4px; }
h2 { font-size: 1.15rem; margin-top: 32px; border-bottom: 2px solid #d7dee8; padding-bottom: 6px; }
h3 { font-size: 1rem; margin-top: 20px; }
.meta { color: #5b6b80; font-size: 0.9rem; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; font-size: 0.85rem; }
th, td { border: 1px solid #d7dee8; padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #f2f5f9; }
tr:nth-child(even) td { background: #fafbfc; }
.metric { display: inline-block; margin: 4px 16px 4px 0; }
.metric strong { font-size: 1.2rem; display: block; }
.note { background: #fff8e6; border-left: 4px solid #e8b93e; padding: 8px 12px; margin: 8px 0; font-size: 0.88rem; }
.limit { color: #5b6b80; font-size: 0.82rem; font-style: italic; }
.badge { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 0.78rem; border: 1px solid #b9c4d4; }
"""


def build_report(
    db: Session,
    dataset_id: str,
    *,
    validation_run_id: str | None = None,
    anomaly_run_id: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, str]:
    """Return (html, filename) for the dataset quality report."""
    settings = settings or get_settings()
    datasets = DatasetService(settings)
    dataset = datasets.get_dataset(db, dataset_id)
    profile = DatasetProfiler(settings).profile(db, dataset_id)

    validation = _validation_section(db, dataset_id, validation_run_id, settings)
    anomaly = _anomaly_section(db, dataset_id, anomaly_run_id, settings)

    generated = _utc_now()
    filename = f"dataguard-report-{dataset_id[:8]}.html"
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>DataGuard report — {_esc(dataset.original_filename)}</title>",
        f"<style>{_CSS}</style></head><body>",
        "<h1>DataGuard data quality report</h1>",
        f'<p class="meta">Generated {generated} · Dataset {_esc(dataset.id)} · '
        f"Report reflects the dataset and the selected/latest analysis runs at generation time.</p>",
        _dataset_section(dataset, profile),
        _profile_section(profile),
        validation,
        anomaly,
        "<p class='limit'>DataGuard reports statistical and rule-based observations only; "
        "flagged values are not proof of incorrect data. Anomalies are unusualness, not errors.</p>",
        "</body></html>",
    ]
    return "".join(parts), filename


def _dataset_section(dataset: Dataset, profile: DatasetProfile) -> str:
    overview = profile.overview
    rows = [
        ("Original filename", dataset.original_filename),
        ("Format", dataset.file_format.upper() + (f" · sheet '{dataset.worksheet_name}'" if dataset.worksheet_name else "")),
        ("File size", f"{dataset.file_size_bytes:,} bytes"),
        ("Uploaded", dataset.uploaded_at),
        ("Encoding", dataset.encoding or "not detected"),
        ("Delimiter", repr(dataset.delimiter) if dataset.delimiter else "n/a"),
        ("Rows", f"{overview.row_count:,}"),
        ("Columns", f"{overview.column_count:,}"),
        ("Memory usage", f"{overview.memory_usage_bytes:,} bytes"),
        ("Duplicate rows", f"{overview.duplicate_row_count:,}"),
        ("Missing cells", f"{overview.missing_cell_count:,}"),
        ("Completeness", f"{overview.completeness_percentage:.2f}%"),
    ]
    body = "".join(f"<tr><th>{_esc(label)}</th><td>{_esc(value)}</td></tr>" for label, value in rows)
    return f"<h2>Dataset</h2><table>{body}</table>"


def _profile_section(profile: DatasetProfile) -> str:
    parts = ["<h2>Column profile</h2><table><tr><th>Column</th><th>Type</th><th>Non-null</th><th>Missing</th><th>Unique</th>"]
    for column in profile.columns:
        parts.append(
            "<tr>"
            f"<td>{_esc(column.name)}</td><td>{_esc(column.inferred_type)}</td>"
            f"<td>{column.non_null_count:,}</td><td>{column.missing_count:,} ({column.missing_percentage:.1f}%)</td>"
            f"<td>{column.unique_count:,}</td></tr>"
        )
    parts.append("</table>")
    if profile.overview.type_distribution:
        dist = ", ".join(f"{item.inferred_type}: {item.count}" for item in profile.overview.type_distribution)
        parts.append(f"<p class='meta'>Detected types — {dist}</p>")
    return "".join(parts)


def _validation_section(db: Session, dataset_id: str, run_id: str | None, settings: Settings) -> str:
    engine = ValidationEngine(settings)
    try:
        run = engine.get_run(db, dataset_id, run_id) if run_id else engine.latest_run(db, dataset_id)
    except ValidationRunNotFoundError:
        if run_id:
            raise
        return "<h2>Validation</h2><p class='meta'>No validation runs recorded for this dataset.</p>"
    except DatasetNotFoundError:
        raise

    results = json.loads(run.results or "[]")
    failures_query = engine.failures_query(db, run)
    total_failures = failures_query.count()
    failures = failures_query.offset(0).limit(_REPORT_ROW_LIMIT).all()

    parts = [
        "<h2>Validation</h2>",
        f"<p class='meta'>Run {run.id} · {_esc(run.started_at)} → {_esc(run.finished_at)}</p>",
        "<div>"
        f"<span class='metric'><strong>{run.rules_evaluated}</strong>rules evaluated</span>"
        f"<span class='metric'><strong>{run.rules_passed}</strong>passed</span>"
        f"<span class='metric'><strong>{run.rules_failed}</strong>failed</span>"
        f"<span class='metric'><strong>{run.records_evaluated:,}</strong>records</span>"
        f"<span class='metric'><strong>{run.total_failures:,}</strong>failures</span>"
        f"<span class='metric'><strong>{run.pass_percentage:.2f}%</strong>pass rate</span>"
        "</div>",
        "<h3>Rule results</h3><table><tr><th>Rule</th><th>Column</th><th>Evaluated</th><th>Passed</th><th>Failed</th><th>Pass %</th></tr>",
    ]
    for item in results:
        parts.append(
            f"<tr><td>{_esc(item.get('rule_name',''))}</td><td>{_esc(item.get('column_name',''))}</td>"
            f"<td>{item.get('records_evaluated',0):,}</td><td>{item.get('passing_records',0):,}</td>"
            f"<td>{item.get('failing_records',0):,}</td><td>{item.get('pass_percentage',0):.2f}%</td></tr>"
        )
    parts.append("</table>")

    parts.append(f"<h3>Failures ({total_failures:,})</h3>")
    if failures:
        parts.append("<table><tr><th>Row</th><th>Column</th><th>Rule</th><th>Kind</th><th>Value</th><th>Reason</th></tr>")
        for row in failures:
            parts.append(
                f"<tr><td>{row.row_index + 1}</td><td>{_esc(row.column_name)}</td><td>{_esc(row.rule_name)}</td>"
                f"<td>{_esc(row.failure_kind)}</td><td>{_esc(row.original_value)}</td><td>{_esc(row.failure_reason)}</td></tr>"
            )
        parts.append("</table>")
        if total_failures > len(failures):
            parts.append(f"<p class='limit'>Showing first {len(failures):,} of {total_failures:,} failures. "
                         "Export the CSV for the complete list.</p>")
    else:
        parts.append("<p class='meta'>No failures recorded for this run.</p>")
    return "".join(parts)


def _anomaly_section(db: Session, dataset_id: str, run_id: str | None, settings: Settings) -> str:
    service = AnomalyService(settings)
    try:
        run = service.get_run(db, dataset_id, run_id) if run_id else service.latest_run(db, dataset_id)
    except AnomalyRunNotFoundError:
        if run_id:
            raise
        return "<h2>Anomaly detection</h2><p class='meta'>No anomaly detection runs recorded for this dataset.</p>"
    except DatasetNotFoundError:
        raise

    notes = json.loads(run.config_snapshot or "[]")
    query = service.anomalies_query(db, run)
    total = query.count()
    anomalies = query.offset(0).limit(_REPORT_ROW_LIMIT).all()

    parts = [
        "<h2>Anomaly detection</h2>",
        f"<p class='meta'>Run {run.id} · {_esc(run.started_at)} → {_esc(run.finished_at)}</p>",
        "<div>"
        f"<span class='metric'><strong>{run.configs_run}</strong>detectors run</span>"
        f"<span class='metric'><strong>{run.columns_analyzed}</strong>columns</span>"
        f"<span class='metric'><strong>{run.records_evaluated:,}</strong>records</span>"
        f"<span class='metric'><strong>{run.anomalies_found:,}</strong>flagged</span>"
        "</div>",
        "<h3>Method notes</h3><table><tr><th>Column</th><th>Method</th><th>Status</th><th>Note</th></tr>",
    ]
    for note in notes:
        parts.append(
            f"<tr><td>{_esc(note.get('column_name',''))}</td><td>{_esc(note.get('method',''))}</td>"
            f"<td>{_esc(note.get('status',''))}</td><td>{_esc(note.get('note') or '')}</td></tr>"
        )
    parts.append("</table>")

    parts.append("<h3>Methods and limitations</h3><table><tr><th>Method</th><th>Description</th><th>Limitation</th></tr>")
    used_methods = {note.get("method") for note in notes} | {row.method for row in anomalies}
    for method in sorted(used_methods):
        spec = METHOD_SPECS.get(method)
        if spec:
            parts.append(f"<tr><td>{_esc(spec['label'])}</td><td>{_esc(spec['description'])}</td><td>{_esc(spec['limitation'])}</td></tr>")
    parts.append("</table>")

    parts.append(f"<h3>Flagged observations ({total:,})</h3>")
    if anomalies:
        parts.append("<table><tr><th>Row</th><th>Column</th><th>Method</th><th>Value</th><th>Observed</th><th>Expected</th><th>Explanation</th></tr>")
        for row in anomalies:
            parts.append(
                f"<tr><td>{row.row_index + 1}</td><td>{_esc(row.column_name)}</td><td>{_esc(row.method)}</td>"
                f"<td>{_esc(row.original_value)}</td><td>{_esc(row.observed_value)}</td>"
                f"<td>{_esc(row.expected)}</td><td>{_esc(row.explanation)}</td></tr>"
            )
        parts.append("</table>")
        if total > len(anomalies):
            parts.append(f"<p class='limit'>Showing first {len(anomalies):,} of {total:,} flagged observations. "
                         "Export the CSV for the complete list.</p>")
    else:
        parts.append("<p class='meta'>No anomalies flagged in this run.</p>")
    return "".join(parts)


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
