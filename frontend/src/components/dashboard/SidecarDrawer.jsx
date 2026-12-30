import { useEffect, useRef, useState } from 'react';
import { X, Loader } from 'lucide-react';
import { api } from '../../api';

/**
 * Sidecar deep-dive: the grounded source document behind a citation, with
 * the Zero-Trust redactions in place.
 */
export default function SidecarDrawer({ request, onClose }) {
  const [doc, setDoc] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const bodyRef = useRef(null);

  useEffect(() => {
    if (!request) return undefined;
    let cancelled = false;

    api
      .documentPreview(request.department, request.sourceFile, request.title, request.snippet)
      .then((data) => {
        if (cancelled) return;
        setDoc(data);
        setLoading(false);
        setTimeout(() => {
          const highlight = bodyRef.current?.querySelector('.chunk-highlight');
          if (highlight) highlight.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 250);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err.message);
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [request]);

  useEffect(() => {
    const onKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (!request) return null;

  const restricted = doc?.classification === 'RESTRICTED';

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} role="presentation" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Source document">
        <div className="drawer-head">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
            <div>
              <span className={`pill ${restricted ? 'pill-negative' : 'pill-accent'}`}>
                {restricted ? 'RESTRICTED RECORD' : 'COMPANY-WIDE POLICY'}
              </span>
              <h2 className="drawer-title">{request.title || 'Document'}</h2>
              <p className="panel-note">
                Node: {String(request.department || '').toUpperCase()} · File: {request.sourceFile || 'ChromaDB record'}
              </p>
            </div>
            <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close document preview">
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="drawer-body" ref={bodyRef}>
          {loading && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--muted)' }}>
              <Loader size={18} className="spin" aria-hidden="true" />
              <span>
                Retrieving grounded document from the <strong>{String(request.department || '').toUpperCase()}</strong> node with
                Zero-Trust clearance verification…
              </span>
            </div>
          )}
          {error && <div className="alert alert-error">{error}</div>}
          {doc && (
            <div dangerouslySetInnerHTML={{ __html: doc.content }} />
          )}
        </div>

        <div className="drawer-foot">
          <span>Highlighted text marks the verified passage</span>
        </div>
      </aside>
    </>
  );
}
