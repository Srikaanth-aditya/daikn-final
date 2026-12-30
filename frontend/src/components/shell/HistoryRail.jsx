import { Plus, Trash2 } from 'lucide-react';
import { relativeTime, dayGroup } from '../../lib/format';

/**
 * The conversation rail. Today the list comes from the browser store; the
 * moment the backend adds sessions (MISSING.md, item 3) this reads from
 * `GET /api/sessions` instead — the shape is already the same.
 */
export default function HistoryRail({ conversations, activeId, onSelect, onNew, onDelete, open, onClose }) {
  // the chat you just used is the one on top, whatever order it was made in
  const recent = [...conversations].sort((a, b) =>
    String(b.updatedAt || b.createdAt || '').localeCompare(String(a.updatedAt || a.createdAt || ''))
  );
  const groups = recent.reduce((acc, conversation) => {
    const key = dayGroup(conversation.updatedAt || conversation.createdAt);
    (acc[key] = acc[key] || []).push(conversation);
    return acc;
  }, {});

  return (
    <aside className={`app-sidebar${open ? ' open' : ''}`} aria-label="Conversations">
      <button className="btn btn-secondary btn-sm" onClick={onNew} style={{ justifyContent: 'flex-start' }}>
        <Plus size={15} aria-hidden="true" />
        New conversation
      </button>

      <div style={{ overflow: 'auto', flex: 1, margin: '0 -4px', padding: '0 4px' }}>
        {conversations.length === 0 ? (
          <p className="rail-empty">No conversations yet. Ask a question to start one.</p>
        ) : (
          Object.entries(groups).map(([group, list]) => (
            <div key={group}>
              <div className="rail-group-label">{group}</div>
              {list.map((conversation) => (
                <div key={conversation.id} style={{ position: 'relative' }}>
                  <button
                    className={`rail-session${conversation.id === activeId ? ' active' : ''}`}
                    onClick={() => {
                      onSelect(conversation.id);
                      onClose?.();
                    }}
                    aria-current={conversation.id === activeId ? 'true' : undefined}
                  >
                    <span className="rail-session-title">{conversation.title || 'New conversation'}</span>
                    <span className="rail-session-meta">
                      {conversation.turns.length} {conversation.turns.length === 1 ? 'question' : 'questions'} ·{' '}
                      {relativeTime(conversation.updatedAt || conversation.createdAt)}
                    </span>
                  </button>
                  <button
                    className="btn btn-ghost btn-sm"
                    onClick={() => onDelete(conversation.id)}
                    aria-label={`Delete ${conversation.title || 'conversation'}`}
                    title="Delete conversation"
                    style={{ position: 'absolute', right: 2, top: 4, padding: 4 }}
                  >
                    <Trash2 size={13} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
