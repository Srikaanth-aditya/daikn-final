import { useEffect } from 'react';
import { X } from 'lucide-react';
import { TurnMetrics, TurnEvaluation } from './evaluation';

/**
 * The detailed insights sheet.
 *
 * It takes the whole area to the right of the history sidebar and slides in
 * from the right, travelling leftwards, so the full record of one answer can
 * be read without squeezing it into the rail.
 */
export default function DetailSheet({ turn, onClose, onOpenSource }) {
  useEffect(() => {
    if (!turn) return undefined;
    const onKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [turn, onClose]);

  if (!turn) return null;

  return (
    <section className="detail-sheet" role="dialog" aria-modal="true" aria-label="Detailed insights">
      <header className="detail-sheet-head">
        <div style={{ minWidth: 0 }}>
          <h2 className="detail-sheet-title">{turn.question}</h2>
          <p className="detail-sheet-sub">
            Everything the mesh recorded for this answer
            {turn?.elapsedMs ? ` · ${(turn.elapsedMs / 1000).toFixed(2)}s` : ''}
          </p>
        </div>
        <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
          <X size={16} aria-hidden="true" />
        </button>
      </header>

      <div className="detail-sheet-body">
        <TurnMetrics turn={turn} />
        <TurnEvaluation turn={turn} onOpenSource={onOpenSource} />
      </div>
    </section>
  );
}
