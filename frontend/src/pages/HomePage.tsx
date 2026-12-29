import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getHealth } from '../services/api';
import type { HealthResponse } from '../types/api';

export default function HomePage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    getHealth()
      .then((response) => {
        if (!cancelled) setHealth(response);
      })
      .catch((reason: unknown) => {
        if (!cancelled) {
          setError(reason instanceof Error ? reason.message : 'Unable to reach DataGuard backend.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="page-stack">
      <section className="page-intro">
        <div className="eyebrow">Local workspace</div>
        <h1>Import data. Understand it clearly.</h1>
        <p className="lede">
          Import data. Understand it clearly. DataGuard imports CSV and Excel datasets locally,
          profiles their structure, runs validation rules and statistical anomaly detection,
          and produces exportable quality reports — all without sending file contents to an
          external service.
        </p>
      </section>
      <Link className="button-primary hero-action" to="/datasets">Open dataset workspace</Link>
      <div className={`status-card ${error ? 'status-error' : health ? 'status-ok' : 'status-pending'}`}>
        <strong>{error ? 'Backend unavailable' : health ? 'Backend connected' : 'Checking backend…'}</strong>
        <span>{error ?? (health ? `Database: ${health.database}` : 'Contacting /api/health')}</span>
      </div>
    </div>
  );
}
