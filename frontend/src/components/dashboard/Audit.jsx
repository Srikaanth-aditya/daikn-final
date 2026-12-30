import { useEffect, useState } from 'react';
import { Download, RefreshCw } from 'lucide-react';
import { api } from '../../api';
import { formatDate, formatTime } from '../../lib/format';

const ACTIONS = [
  { id: '', label: 'All actions' },
  { id: 'LOGIN', label: 'Logins' },
  { id: 'QUERY', label: 'Queries' },
  { id: 'INGEST_FILE', label: 'Ingestions' },
  { id: 'INGEST_DENIED', label: 'Ingest denied' },
  { id: 'LOGOUT', label: 'Logouts' },
];

export default function Audit({ isAdmin }) {
  const [logs, setLogs] = useState([]);
  const [users, setUsers] = useState([]);
  const [action, setAction] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [exporting, setExporting] = useState('');
  const [chain, setChain] = useState(null);

  const load = async (nextAction = action) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.audit(nextAction);
      setLogs(data.logs || []);
      if (isAdmin) {
        const userData = await api.users();
        setUsers(userData.users || []);
        const verified = await api.verifyAudit();
        setChain(verified);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const exportAudit = async (format) => {
    setExporting(format);
    try {
      const res = await api.exportAudit(format);
      if (!res.ok) throw new Error('Export failed');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `daikn_audit.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch {
      window.location.href = `/api/audit/export?format=${format}&token=${encodeURIComponent(sessionStorage.getItem('daikn_token') || '')}`;
    } finally {
      setTimeout(() => setExporting(''), 1200);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Security &amp; Audit</h1>
          <p className="page-sub">Every authentication, query, ingestion and denial is recorded.</p>
        </div>
        <div className="page-actions">
          {chain && (
            <span className={`pill ${chain.intact ? 'pill-positive' : 'pill-negative'}`}>
              {chain.intact ? `Chain verified · ${chain.rows} rows` : `Chain broken at row ${chain.broken_at}`}
            </span>
          )}
          <button className="btn btn-secondary btn-sm" onClick={() => exportAudit('csv')} disabled={!!exporting}>
            <Download size={14} aria-hidden="true" />
            CSV
          </button>
          <button className="btn btn-secondary btn-sm" onClick={() => exportAudit('json')} disabled={!!exporting}>
            <Download size={14} aria-hidden="true" />
            JSON
          </button>
          <button className="btn btn-sm" onClick={() => load()}>
            <RefreshCw size={14} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      <div className="kpi-strip">
        <div className="kpi-cell">
          <span className="kpi-label">Total events</span>
          <span className="kpi-value">{logs.length}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Denials</span>
          <span className="kpi-value">{logs.filter((log) => String(log.action || '').includes('DENIED')).length}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Ingestions</span>
          <span className="kpi-value">{logs.filter((log) => String(log.action || '').includes('INGEST')).length}</span>
        </div>
        <div className="kpi-cell">
          <span className="kpi-label">Users</span>
          <span className="kpi-value">{isAdmin ? users.length : '—'}</span>
        </div>
      </div>

      <section className="panel" style={{ marginTop: 'var(--gap)' }}>
        <div className="panel-head">
          <h2 className="panel-title">Audit trail</h2>
          <select
            className="select"
            style={{ width: 180 }}
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              load(e.target.value);
            }}
            aria-label="Filter by action"
          >
            {ACTIONS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <div className="panel-body flush">
          {error && (
            <div style={{ padding: 16 }}>
              <div className="alert alert-error">{error}</div>
            </div>
          )}
          {loading ? (
            <div style={{ padding: 16, display: 'grid', gap: 10 }}>
              {[0, 1, 2, 3].map((row) => (
                <div key={row} className="skeleton" style={{ height: 18 }} />
              ))}
            </div>
          ) : logs.length === 0 ? (
            <div className="empty-state">
              <h3>No audit entries</h3>
              <p>Nothing has been recorded for this filter yet.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>User</th>
                    <th>Role</th>
                    <th>Action</th>
                    <th>Status</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((log, index) => (
                    <tr key={`${log.timestamp}-${index}`}>
                      <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                        {formatDate(log.timestamp)} {formatTime(log.timestamp)}
                      </td>
                      <td className="identity">{log.username}</td>
                      <td className="mono">{String(log.role || '').toUpperCase()}</td>
                      <td>
                        <span className="pill pill-neutral">{log.action}</span>
                      </td>
                      <td>
                        <span className={`pill ${String(log.status || 'SUCCESS').toLowerCase() === 'success' ? 'pill-positive' : 'pill-negative'}`}>
                          {log.status || 'SUCCESS'}
                        </span>
                      </td>
                      <td style={{ color: 'var(--muted)' }}>{log.detail || ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {isAdmin && (
        <section className="panel" style={{ marginTop: 'var(--gap)' }}>
          <div className="panel-head">
            <h2 className="panel-title">User directory</h2>
            <span className="panel-note">Managed accounts</span>
          </div>
          <div className="panel-body flush">
            {users.length === 0 ? (
              <div className="empty-state">
                <p>No accounts returned.</p>
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Username</th>
                      <th>Full name</th>
                      <th>Role</th>
                      <th>Department</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((user) => (
                      <tr key={user.id}>
                        <td className="mono">{user.id}</td>
                        <td className="identity">{user.username}</td>
                        <td>{user.name}</td>
                        <td className="mono">{String(user.role || '').toUpperCase()}</td>
                        <td className="mono">{String(user.department || 'ALL').toUpperCase()}</td>
                        <td>
                          <span className={`pill ${user.is_active ? 'pill-positive' : 'pill-neutral'}`}>
                            {user.is_active ? 'ACTIVE' : 'INACTIVE'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}
    </>
  );
}
