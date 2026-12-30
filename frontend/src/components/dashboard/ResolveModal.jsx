import { useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../../api';
import { formatDate } from '../../lib/format';

/**
 * Conflict review — the two contradicting clauses side by side, the root
 * cause, the recommendation, and the note that records the resolution.
 */
export default function ResolveModal({ conflict, onClose, onResolved }) {
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  if (!conflict) return null;

  const deptA = String(conflict.dept_a || 'HR').toUpperCase();
  const deptB = String(conflict.dept_b || 'FINANCE').toUpperCase();

  const submit = async (event) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await api.resolveConflict(conflict.id, note);
      onResolved?.();
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-label="Resolve policy conflict"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-head">
          <h2 className="modal-title">Harmonize: {conflict.title}</h2>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <p className="panel-note" style={{ marginTop: 0 }}>
          {conflict.category || 'POLICY'} · {deptA} ↔ {deptB} · found {formatDate(conflict.created_at)}
        </p>

        <div className="conflict-pair">
          <div className="excerpt dept-a">
            <div className="excerpt-dept">[{deptA} NODE]</div>
            <div className="excerpt-quote">{conflict.doc_a_title}</div>
            <div className="excerpt-quote">“{conflict.doc_a_excerpt}”</div>
          </div>
          <div className="excerpt dept-b">
            <div className="excerpt-dept">[{deptB} NODE]</div>
            <div className="excerpt-quote">{conflict.doc_b_title}</div>
            <div className="excerpt-quote">“{conflict.doc_b_excerpt}”</div>
          </div>
        </div>

        <div className="analysis-row">
          <span className="analysis-key">Cause</span>
          <span>{conflict.root_cause}</span>
        </div>
        <div className="analysis-row">
          <span className="analysis-key">Recommendation</span>
          <span>{conflict.recommended_resolution}</span>
        </div>

        <form onSubmit={submit} style={{ marginTop: 16 }}>
          <div className="field">
            <label className="field-label" htmlFor="resolve-note">
              Resolution note
            </label>
            <textarea
              id="resolve-note"
              className="textarea"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder="e.g. Approved 45-day grace period across HR and Finance policies with Director-level sign-off."
            />
          </div>

          {error && (
            <div className="alert alert-error" style={{ marginTop: 12 }} role="alert">
              {error}
            </div>
          )}

          <div className="modal-foot">
            <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-sm" disabled={saving}>
              {saving ? 'Resolving…' : 'Confirm resolution'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
