import { useEffect, useState } from 'react';
import { api } from '../../api';
import { formatDate } from '../../lib/format';

const STATUS_FILTERS = [
  { id: 'ALL', label: 'All' },
  { id: 'ACTIVE', label: 'Unresolved' },
  { id: 'RESOLVED', label: 'Resolved' },
];

export default function Conflicts({ onOpenConflict, onCountChange }) {
  const [status, setStatus] = useState('ALL');
  const [severity, setSeverity] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [scanning, setScanning] = useState(false);

  const load = async (nextStatus = status, nextSeverity = severity) => {
    setLoading(true);
    setError(null);
    try {
      const response = await api.conflicts(nextStatus, nextSeverity);
      setData(response);
      onCountChange?.(response.metrics?.active || 0);
    } catch (err) {
      setError(err.message);
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  // Load once on mount; the filter buttons call load() with their own values.
  useEffect(() => {
    load('ALL', '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyFilters = (nextStatus, nextSeverity) => {
    setStatus(nextStatus);
    setSeverity(nextSeverity);
    load(nextStatus, nextSeverity);
  };

  const scan = async () => {
    setScanning(true);
    setError(null);
    try {
      await api.scanConflicts();
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setScanning(false);
    }
  };

  const metrics = data?.metrics || {};
  const conflicts = data?.conflicts || [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Policy conflicts</h1>
          <p className="page-sub">
            Contradictory procedures, SLA drift and timeline mismatches found across the knowledge nodes.
          </p>
        </div>
        <div className="page-actions">
          <button className="btn btn-accent" onClick={scan} disabled={scanning}>
            {scanning ? 'Scanning…' : 'Scan policies'}
          </button>
        </div>
      </div>

      <div className="kpi-strip">
        <div className="kpi-cell">
          <span className="kpi-label">Total items</span>
          <span className="kpi-value">{metrics.total ?? 0}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Critical</span>
          <span className="kpi-value">{metrics.critical ?? 0}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Warnings</span>
          <span className="kpi-value">{Math.max(0, (metrics.active ?? 0) - (metrics.critical ?? 0))}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Resolved</span>
          <span className="kpi-value">{metrics.resolved ?? 0}</span>
        </div>
      </div>

      <section className="panel" style={{ marginTop: 'var(--gap)' }}>
        <div className="panel-head">
          <div className="segmented" role="group" aria-label="Status filter">
            {STATUS_FILTERS.map((filter) => (
              <button
                key={filter.id}
                className={`chip${status === filter.id ? ' active' : ''}`}
                onClick={() => applyFilters(filter.id, severity)}
              >
                {filter.label}
              </button>
            ))}
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <select
              className="select"
              style={{ width: 180 }}
              value={severity}
              onChange={(e) => applyFilters(status, e.target.value)}
              aria-label="Severity filter"
            >
              <option value="">All severities</option>
              <option value="CRITICAL">Critical</option>
              <option value="WARNING">Warning</option>
              <option value="ADVISORY">Advisory</option>
            </select>
            <span className="panel-note">{conflicts.length} shown</span>
          </div>
        </div>

        <div className="panel-body flush">
          {error && (
            <div style={{ padding: 16 }}>
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            </div>
          )}

          {loading ? (
            <div style={{ padding: 16, display: 'grid', gap: 10 }}>
              {[0, 1, 2].map((row) => (
                <div key={row} className="skeleton" style={{ height: 18 }} />
              ))}
            </div>
          ) : conflicts.length === 0 ? (
            <div className="empty-state">
              <h3>No policy conflicts</h3>
              <p>All monitored departmental policies and SLAs are aligned.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Severity</th>
                    <th>Conflict</th>
                    <th>Nodes</th>
                    <th>Category</th>
                    <th>Discovered</th>
                    <th className="num">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {conflicts.map((conflict) => {
                    const resolved = conflict.status === 'RESOLVED';
                    return (
                      <tr key={conflict.id}>
                        <td>
                          <span className={`pill ${resolved ? 'pill-positive' : conflict.severity === 'CRITICAL' ? 'pill-negative' : conflict.severity === 'WARNING' ? 'pill-warning' : 'pill-neutral'}`}>
                            {resolved ? 'RESOLVED' : conflict.severity}
                          </span>
                        </td>
                        <td className="identity">{conflict.title}</td>
                        <td className="mono">
                          {String(conflict.dept_a || 'HR').toUpperCase()} ↔ {String(conflict.dept_b || 'FINANCE').toUpperCase()}
                        </td>
                        <td className="mono">{conflict.category || 'POLICY'}</td>
                        <td className="mono">{formatDate(conflict.created_at)}</td>
                        <td className="num">
                          {resolved ? (
                            <span className="panel-note">by {conflict.resolved_by || 'admin'}</span>
                          ) : (
                            <button className="btn btn-secondary btn-sm" onClick={() => onOpenConflict(conflict)}>
                              Review
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
