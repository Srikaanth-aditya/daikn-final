import { useEffect, useRef } from 'react';
import { ArrowUp, Square, Plus } from 'lucide-react';

/**
 * The composer. Always at the bottom of the cockpit, always ready.
 * Enter sends, Shift+Enter breaks the line, Escape stops a running query.
 */
export default function Composer({ value, onChange, onSubmit, onStop, running, suggestions = [], onSuggestion, scopeLabel, onNew }) {
  const inputRef = useRef(null);
  const sendRef = useRef(null);

  // Grow with the content, up to the CSS cap.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  const onKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      onSubmit();
    } else if (event.key === 'Escape' && running) {
      event.preventDefault();
      onStop();
    }
  };

  return (
    <div className="composer">
      <div className="composer-inner">
        {suggestions.length > 0 && (
          <div className="composer-suggestions">
            <span className="panel-note">{running ? 'Ask next' : 'Try asking'}</span>
            {suggestions.map((suggestion) => (
              <button
                key={suggestion.label}
                className="prompt-chip"
                onClick={() => onSuggestion(suggestion)}
                disabled={running}
              >
                {suggestion.label}
              </button>
            ))}
          </div>
        )}

        <div className="composer-row">
          <button className="composer-new" onClick={onNew} aria-label="New conversation" title="New conversation">
            <Plus size={16} aria-hidden="true" />
          </button>
          <div className="composer-field">
          <textarea
            ref={inputRef}
            className="composer-input"
            value={value}
            rows={1}
            placeholder="Ask anything across your organization's knowledge…"
            aria-label="Ask DAIKN"
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={onKeyDown}
          />
          {running ? (
            <button ref={sendRef} className="composer-send stop" onClick={onStop} aria-label="Stop">
              <Square size={14} fill="currentColor" aria-hidden="true" />
            </button>
          ) : (
            <button
              ref={sendRef}
              className="composer-send"
              onClick={onSubmit}
              disabled={!value.trim()}
              aria-label="Send"
            >
              <ArrowUp size={16} aria-hidden="true" />
            </button>
          )}
          </div>
        </div>

        <div className="composer-foot">
          <span>{scopeLabel || 'Grounded across your authorized nodes · every answer carries its sources'}</span>
          <span>Enter to send · Shift+Enter for a new line</span>
        </div>
      </div>
    </div>
  );
}
