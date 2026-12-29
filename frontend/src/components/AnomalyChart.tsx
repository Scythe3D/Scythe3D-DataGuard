import { useEffect, useRef, useState } from 'react';
import Plotly from 'plotly.js-dist-min';
import { ApiError, getColumnValues } from '../services/api';
import type { AnomalyResult } from '../types/anomaly';

interface AnomalyChartProps {
  datasetId: string;
  columnIndex: number;
  columnName: string;
  anomalies: AnomalyResult[];
}

const NUMERIC_TYPES = new Set(['integer', 'float']);

export default function AnomalyChart({ datasetId, columnIndex, columnName, anomalies }: AnomalyChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const container = containerRef.current;
    setLoading(true);
    setError(null);

    getColumnValues(datasetId, columnIndex)
      .then((data) => {
        if (cancelled || !container) return;
        if (!NUMERIC_TYPES.has(data.inferred_type)) {
          setError(`Chart unavailable: “${columnName}" is detected as ${data.inferred_type}.`);
          return;
        }
        const points = data.values
          .map((value, position) => ({ x: data.row_indices[position] + 1, y: Number(value), raw: value }))
          .filter((point) => Number.isFinite(point.y));
        const anomalyRows = new Set(anomalies.map((item) => item.row_index + 1));
        const flagged = points.filter((point) => anomalyRows.has(point.x));
        const normal = points.filter((point) => !anomalyRows.has(point.x));

        const layout: Partial<Plotly.Layout> = {
          title: { text: columnName, font: { size: 14 } },
          xaxis: { title: { text: 'Row number' }, gridcolor: '#eceff3' },
          yaxis: { title: { text: 'Value' }, gridcolor: '#eceff3' },
          paper_bgcolor: 'rgba(0,0,0,0)',
          plot_bgcolor: 'rgba(0,0,0,0)',
          margin: { t: 40, r: 16, b: 40, l: 56 },
          showlegend: true,
          legend: { orientation: 'h', y: -0.2 },
          hovermode: 'closest',
        };
        const config: Partial<Plotly.Config> = { displayModeBar: false, responsive: true };
        const traces: Partial<Plotly.PlotData>[] = [
          {
            x: normal.map((point) => point.x),
            y: normal.map((point) => point.y),
            type: 'scatter',
            mode: 'markers',
            name: 'Values',
            marker: { color: '#4f7cff', size: 5, opacity: 0.55 },
            hovertemplate: 'Row %{x}<br>%{y}<extra></extra>',
          },
          {
            x: flagged.map((point) => point.x),
            y: flagged.map((point) => point.y),
            type: 'scatter',
            mode: 'markers',
            name: 'Flagged anomalies',
            marker: { color: '#d64545', size: 9, symbol: 'diamond' },
            hovertemplate: 'Row %{x}<br>%{y}<extra></extra>',
          },
        ];
        Plotly.react(container, traces, layout, config).catch(() => undefined);
      })
      .catch((reason) => {
        if (!cancelled) setError(reason instanceof ApiError ? reason.message : 'Unable to load column values.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      if (container) Plotly.purge(container);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId, columnIndex, anomalies.length]);

  return (
    <div className="chart-panel">
      <div className="chart-title">{columnName} — value distribution</div>
      {loading ? <div className="state-message">Loading chart…</div> : null}
      {error ? <div className="inline-error" role="alert">{error}</div> : null}
      <div ref={containerRef} className="plotly-chart" style={{ minHeight: 280 }} />
    </div>
  );
}
