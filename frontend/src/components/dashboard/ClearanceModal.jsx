import { X, Lock } from 'lucide-react';

/** Shown when a source record is classified RESTRICTED for this role. */
export default function ClearanceModal({ record, onClose }) {
  if (!record) return null;

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="Clearance level insufficient"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-head">
          <h2 className="modal-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Lock size={16} aria-hidden="true" />
            Clearance level insufficient
          </h2>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <p style={{ fontSize: 14, lineHeight: 1.6, color: 'var(--muted)' }}>
          Access denied: the record <strong>“{record.title}”</strong> in the{' '}
          <strong>{String(record.department || '').toUpperCase()} Node</strong> is classified as{' '}
          <strong>RESTRICTED</strong>. While factual claims derived from it are verified by the DAIKN
          grounding guard, viewing the complete raw document requires department leadership or
          administrator clearance.
        </p>
        <div className="modal-foot">
          <button className="btn btn-secondary btn-sm" onClick={onClose}>
            Acknowledged
          </button>
        </div>
      </div>
    </div>
  );
}
