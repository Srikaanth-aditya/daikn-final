import { Lock, FileText } from 'lucide-react';
import { formatNumber } from '../../lib/format';

const DASH = '—';

const trim = (text, max) => (String(text).length > max ? `${String(text).slice(0, max).trim()}…` : String(text));

const Row = ({ label, value, dim }) => (
  <div className="eval-row">
    <span className="eval-label">{label}</span>
    <span className={`eval-value${dim ? ' dim' : ''}`}>{value}</span>
  </div>
);

/** The metrics that matter for one answer, at a glance. */
export function TurnMetrics({ turn, compact = false }) {
  const telemetry = turn?.telemetry || {};
  const confidence = typeof turn?.confidence === 'number' ? turn.confidence : null;
  const retrieved = telemetry.total_retrieved;
  const kept = telemetry.total_filtered;
  const targets = telemetry.target_departments || [];
  return (
    <div className={`eval-metrics${compact ? ' compact' : ''}`}>
      <div className="eval-metric">
        <span className="eval-metric-value">{confidence != null ? `${confidence}%` : DASH}</span>
        <span className="eval-metric-label">Grounded</span>
      </div>
      <div className="eval-metric">
        <span className="eval-metric-value">
          {retrieved != null ? `${kept ?? DASH} / ${retrieved}` : DASH}
        </span>
        <span className="eval-metric-label">Chunks kept</span>
      </div>
      <div className="eval-metric">
        <span className="eval-metric-value">{targets.length || DASH}</span>
        <span className="eval-metric-label">Nodes queried</span>
      </div>
      <div className="eval-metric">
        <span className="eval-metric-value">
          {turn?.elapsedMs ? `${(turn.elapsedMs / 1000).toFixed(1)}s` : DASH}
        </span>
        <span className="eval-metric-label">Elapsed</span>
      </div>
    </div>
  );
}

/** The full evaluation: everything the API knows about one answer. */
export function TurnEvaluation({ turn, onOpenSource }) {
  const telemetry = turn?.telemetry || {};
  const sources = turn?.sources || [];
  const confidence = typeof turn?.confidence === 'number' ? turn.confidence : null;
  const retrieved = telemetry.total_retrieved;
  const kept = telemetry.total_filtered;
  const pruned = telemetry.chunks_pruned;
  const targets = telemetry.target_departments || [];
  const blocked = telemetry.restricted_departments || [];
  const offline = telemetry.offline_departments || [];
  const nodeHits = telemetry.node_hits || [];
  const timings = telemetry.stage_timings || null;
  const redactions = turn?.privacy_shield?.has_redactions ? turn.privacy_shield.redactions_count : 0;

  return (
    <>
      <section className="eval-group">
        <div className="eval-title">Query processing</div>
        <Row label="Intent" value={telemetry.agent1_intent ? trim(telemetry.agent1_intent, 60) : DASH} dim={!telemetry.agent1_intent} />
        <Row label="Elapsed" value={turn?.elapsedMs ? `${(turn.elapsedMs / 1000).toFixed(2)}s` : DASH} dim={!turn?.elapsedMs} />
        <Row label="Nodes queried" value={targets.length ? targets.join(', ') : DASH} dim={!targets.length} />
        <Row label="Nodes blocked" value={blocked.length ? blocked.join(', ') : 'none'} dim={!blocked.length} />
        <Row label="Offline" value={offline.length ? offline.join(', ') : 'none'} dim={!offline.length} />
        <Row label="Served from cache" value={telemetry.cache_hit ? 'yes' : 'no'} />
        <Row label="Redacted fields" value={redactions || 'none'} dim={!redactions} />
        {timings
          ? Object.entries(timings).map(([key, value]) => (
              <Row key={key} label={key.replace(/_ms$/, '').replace(/_/g, ' ')} value={`${value} ms`} />
            ))
          : <Row label="Stage timings" value={DASH} dim />}
      </section>

      <section className="eval-group">
        <div className="eval-title">Retrieval</div>
        <Row label="Chunks found" value={retrieved ?? DASH} dim={retrieved === undefined} />
        <Row label="Chunks kept" value={kept ?? DASH} dim={kept === undefined} />
        <Row label="Pruned" value={pruned ?? DASH} dim={pruned === undefined} />
        {typeof retrieved === 'number' && retrieved > 0 && (
          <div className="eval-bar" aria-hidden="true">
            <span style={{ width: `${Math.round(((kept ?? 0) / retrieved) * 100)}%` }} />
          </div>
        )}
        {nodeHits.length > 0 && (
          <div style={{ marginTop: 10 }}>
            {nodeHits.map((hit) => (
              <div className="eval-node" key={hit.department}>
                <span className="eval-node-name">{String(hit.department).toUpperCase()}</span>
                <span className="eval-node-meta">
                  {formatNumber(hit.chunks)} chunks
                  {hit.latency_ms != null ? ` · ${hit.latency_ms}ms` : ''}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="eval-group">
        <div className="eval-title">Verification</div>
        <Row label="Verdict" value={turn?.verification_verdict || DASH} dim={!turn?.verification_verdict} />
        <Row label="Confidence" value={confidence != null ? `${confidence}%` : DASH} dim={confidence == null} />
        <Row
          label="Claims checked"
          value={turn?.verification?.claims_total ?? DASH}
          dim={turn?.verification?.claims_total === undefined}
        />
        {turn?.verification_reasoning && (
          <p style={{ fontSize: 12, color: 'var(--muted)', marginTop: 8, lineHeight: 1.5 }}>
            {turn.verification_reasoning}
          </p>
        )}
      </section>

      <section className="eval-group">
        <div className="eval-title">Sources · {sources.length}</div>
        {sources.length === 0 ? (
          <p className="rail-empty">No sources were required for this answer.</p>
        ) : (
          sources.map((source, index) => (
            <button className="eval-source" key={`${source.title}-${index}`} onClick={() => onOpenSource?.(source, index)}>
              <span className="eval-source-title">{source.title}</span>
              <span className="eval-source-meta">
                {source.classification === 'RESTRICTED' ? (
                  <>
                    <Lock size={11} aria-hidden="true" /> RESTRICTED
                  </>
                ) : (
                  <FileText size={11} aria-hidden="true" />
                )}
                <span>{String(source.department || '').toUpperCase()}</span>
                {source.relevance != null && <span>· {Math.round(source.relevance * 100)}%</span>}
              </span>
              {source.chunk_snippet && <span className="eval-source-snippet">{source.chunk_snippet}</span>}
            </button>
          ))
        )}
      </section>
    </>
  );
}

