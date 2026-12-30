import { useEffect, useState } from 'react';
import { FlaskConical, RefreshCw } from 'lucide-react';
import { api } from '../../api';
import { formatNumber } from '../../lib/format';

/**
 * The benchmark: what the evaluation harness measured on the last run.
 * The numbers come from `python -m eval.runner` in backend/, which drives
 * the live API with a gold set of questions and checks what came back.
 */

const KPI = ({ label, value, tone }) => (
  <div className="kpi-cell">
    <span className="kpi-label">{label}</span>
    <span className="kpi-value">{value}</span>
    {tone ? <span className="meta-label">{tone}</span> : null}
  </div>
);

const yesNo = (value) =>
  value === null || value === undefined ? '—' : value ? 'yes' : 'no';

const Verdict = ({ verdict }) => {
  const value = String(verdict || 'NONE').toUpperCase();
  const cls = value.includes('FAIL') ? 'pill-negative' : value.includes('FLAG') ? 'pill-warning' : 'pill-positive';
  return <span className={`pill ${cls}`}>{value}</span>;
};

export default function Benchmark() {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState('loading');
  const [error, setError] = useState(null);

  const load = async () => {
    setStatus('loading');
    setError(null);
    try {
      const response = await api.evaluation();
      setData(response);
      setStatus(response.status === 'empty' ? 'empty' : 'ready');
    } catch (err) {
      setError(err.message);
      setStatus('error');
    }
  };

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    load();
  }, []);

  if (status === 'loading') {
    return <div className="empty-state"><h3>Reading the last benchmark run…</h3></div>;
  }

  if (status === 'error') {
    return <div className="alert alert-error">{error}</div>;
  }

  if (status === 'empty') {
    return (
      <div className="empty-state">
        <h3>No benchmark yet</h3>
        <p>{data?.message}</p>
      </div>
    );
  }

  const summary = data.summary || {};
  const items = data.items || [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Evaluation</h1>
          <p className="page-sub">
            A gold set of {summary.questions} questions run against the live API: did the right passage get
            retrieved, did the answer stay inside it, and did anything reach a caller who is not cleared for it.
          </p>
        </div>
        <div className="page-actions">
          <button className="btn btn-secondary btn-sm" onClick={load}>
            <RefreshCw size={14} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      <div className="kpi-strip">
        <KPI label="Context recall" value={summary.context_recall_pct != null ? `${summary.context_recall_pct}%` : '—'} />
        <KPI label="Answer grounded" value={summary.answer_grounding_pct != null ? `${summary.answer_grounding_pct}%` : '—'} />
        <KPI label="Access refused" value={summary.access_refused_pct != null ? `${summary.access_refused_pct}%` : '—'} />
        <KPI label="RBAC leaks" value={formatNumber(summary.rbac_leaks ?? 0)} tone="must be 0" />
        <KPI label="Redaction leaks" value={formatNumber(summary.money_leaks ?? 0)} tone="must be 0" />
        <KPI label="p50 latency" value={summary.latency_p50_ms != null ? `${formatNumber(summary.latency_p50_ms)} ms` : '—'} />
        <KPI label="p95 latency" value={summary.latency_p95_ms != null ? `${formatNumber(summary.latency_p95_ms)} ms` : '—'} />
        <KPI label="Mean confidence" value={summary.mean_confidence != null ? `${summary.mean_confidence}%` : '—'} />
      </div>

      <section className="panel" style={{ marginTop: 'var(--gap)' }}>
        <div className="panel-head">
          <h2 className="panel-title">
            <FlaskConical size={14} aria-hidden="true" />
            Run
          </h2>
          <span className="panel-note">
            {data.generated_at ? new Date(data.generated_at).toLocaleString() : '—'} · {data.corpus}
            {data.mode ? ` · ${data.mode}` : ''}
            {data.model ? ` · ${data.model}` : ''}
          </span>
        </div>
        <div className="panel-body flush">
          <div className="meta-grid" style={{ padding: 16 }}>
            <div>
              <span className="meta-label">Questions</span>
              <span className="meta-value">{summary.questions}</span>
            </div>
            <div>
              <span className="meta-label">Answered</span>
              <span className="meta-value">{summary.answered}</span>
            </div>
            <div>
              <span className="meta-label">Errors</span>
              <span className="meta-value">{summary.errors}</span>
            </div>
            <div>
              <span className="meta-label">Written by the model</span>
              <span className="meta-value">{summary.llm_synthesis_pct != null ? `${summary.llm_synthesis_pct}%` : '—'}</span>
            </div>
            <div>
              <span className="meta-label">Mean latency</span>
              <span className="meta-value">{summary.latency_mean_ms != null ? `${formatNumber(summary.latency_mean_ms)} ms` : '—'}</span>
            </div>
            <div>
              <span className="meta-label">Verdicts</span>
              <span className="meta-value">
                {Object.entries(summary.verdicts || {}).map(([k, v]) => `${k} ${v}`).join(' · ') || '—'}
              </span>
            </div>
          </div>
        </div>
      </section>

      {summary.llm_note && (
        <div className="alert alert-info" style={{ marginTop: 'var(--gap)' }}>
          {summary.llm_note}
        </div>
      )}

      <section className="panel" style={{ marginTop: 'var(--gap)' }}>
        <div className="panel-head">
          <h2 className="panel-title">Per question</h2>
          <span className="panel-note">What the harness saw</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Question</th>
                <th>Role</th>
                <th>Nodes</th>
                <th>Recall</th>
                <th>Grounded</th>
                <th>Leaks</th>
                <th>Verdict</th>
                <th>Latency</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <span className="identity">{item.question}</span>
                  </td>
                  <td className="mono">{String(item.role || '').toUpperCase()}</td>
                  <td className="mono">{(item.retrieved_departments || []).join(', ') || '—'}</td>
                  <td>{yesNo(item.context_recall)}</td>
                  <td>{yesNo(item.grounded)}</td>
                  <td>
                    {(item.leaks?.length || item.money_leaks?.length) ? (
                      <span className="pill pill-negative">
                        {(item.leaks?.length || 0) + (item.money_leaks?.length || 0)}
                      </span>
                    ) : (
                      <span className="pill pill-positive">0</span>
                    )}
                  </td>
                  <td><Verdict verdict={item.verdict} /></td>
                  <td className="num mono">{item.latency_ms != null ? `${item.latency_ms} ms` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
