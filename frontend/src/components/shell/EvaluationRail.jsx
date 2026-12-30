import { ChevronRight, Lock, FileText, ArrowRight } from 'lucide-react';
import { TurnMetrics } from '../dashboard/evaluation';
import { newestFirst } from '../../lib/format';

const verdictTone = (verdict) => {
  const value = String(verdict || '').toUpperCase();
  if (value.includes('FAIL') || value.includes('REJECT')) return 'pill-negative';
  if (value.includes('FLAG') || value.includes('PARTIAL')) return 'pill-warning';
  return 'pill-positive';
};

/**
 * The evaluation rail: the conversation as an index.
 *
 * Each turn shows a short brief. Expanding it shows the metrics that matter
 * and the sources; "Show detailed insights" opens the full record in place,
 * in the same list, so the rail reads as one column of evidence.
 */
export default function EvaluationRail({
  turns,
  expandedId,
  onToggle,
  onOpenDetail,
  onOpenSource,
  open,
}) {

  return (
    <aside className={`app-rail${open ? ' open' : ''}`} aria-label="Query evaluations">
      <div className="rail-head">
        <span className="rail-title">Evaluations</span>
      </div>

      {turns.length === 0 ? (
        <p className="rail-empty">Ask a question and its evaluation appears here.</p>
      ) : (
        <div className="eval-list">
          {newestFirst(turns).map((turn) => {
            const expanded = turn.id === expandedId;
            const sources = turn.sources?.length || 0;
            return (
              <div className={`eval-item${expanded ? ' open' : ''}`} key={turn.id}>
                <button
                  className="eval-item-head"
                  onClick={() => onToggle(turn)}
                  aria-expanded={expanded}
                >
                  <ChevronRight size={13} aria-hidden="true" className="eval-item-chevron" />
                  <span className="eval-item-title">{turn.question}</span>
                </button>

                <div className="eval-item-brief">
                  <span className={`pill ${verdictTone(turn.verification_verdict)}`}>
                    {String(turn.verification_verdict || 'PENDING').toUpperCase()}
                  </span>
                  <span>{turn.confidence != null ? `${turn.confidence}%` : '—'}</span>
                  <span>·</span>
                  <span>
                    {sources} {sources === 1 ? 'source' : 'sources'}
                  </span>
                </div>

                {expanded && (
                  <div className="eval-item-body">
                    <TurnMetrics turn={turn} compact />

                    <div className="eval-title" style={{ marginTop: 12 }}>
                      Sources · {sources}
                    </div>
                    {sources === 0 ? (
                      <p className="rail-empty">No sources were required for this answer.</p>
                    ) : (
                      turn.sources.map((source, index) => (
                        <button
                          className="eval-source compact"
                          key={`${source.title}-${index}`}
                          onClick={() => onOpenSource(source, index)}
                        >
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
                          </span>
                        </button>
                      ))
                    )}

                    <button className="eval-detail-link" onClick={() => onOpenDetail(turn)}>
                      Show detailed insights
                      <ArrowRight size={13} aria-hidden="true" />
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </aside>
  );
}
