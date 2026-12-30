import { forwardRef, useState } from 'react';
import { ChevronRight, Copy, RefreshCw, AlertCircle } from 'lucide-react';
import { formatMarkdown, firstParagraph } from '../../lib/markdown';

const verdictTone = (verdict) => {
  const value = String(verdict || '').toUpperCase();
  if (value.includes('FAIL') || value.includes('REJECT')) return 'negative';
  if (value.includes('FLAG') || value.includes('PARTIAL')) return 'warning';
  return '';
};

const summaryOf = (turn) => {
  if (turn.summary) return turn.summary;
  const html = formatMarkdown(turn.answer || '');
  // The API does not send a summary yet (MISSING.md, item 1) — fall back to the
  // lead of the answer.
  const text = html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  return firstParagraph(text);
};

/** One exchange: the question, the grounded answer, and the evidence behind it. */
const ChatTurn = forwardRef(function ChatTurn({ turn, onRegenerate, onFollowUp }, ref) {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);

  const summary = summaryOf(turn);
  const answerHtml = turn.answer ? formatMarkdown(turn.answer) : '';

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(turn.answer || summary);
      setCopied(true);
      setTimeout(() => setCopied(false), 1200);
    } catch {
      setCopied(false);
    }
  };

  return (
    <article className="chat-turn" ref={ref}>
      <div className="chat-question">
        <span>{turn.question}</span>
      </div>

      {turn.status === 'running' && (
        <div className="chat-answer">
          <div className="chat-running">
            <span className="retrieving-dot" aria-hidden="true" />
            <span>{turn.stageLabel || 'Analyzing intent and routing nodes…'}</span>
          </div>
        </div>
      )}

      {turn.status === 'error' && (
        <div className="chat-answer">
          <div className="chat-error alert alert-error" role="alert">
            <AlertCircle size={15} aria-hidden="true" />
            <span>{turn.error}</span>
          </div>
          <button className="chat-toggle" onClick={() => onRegenerate(turn)}>
            <RefreshCw size={13} aria-hidden="true" />
            Try again
          </button>
        </div>
      )}

      {turn.status === 'stopped' && (
        <div className="chat-answer">
          <p className="chat-summary" style={{ color: 'var(--muted)' }}>
            Stopped before the answer came back.
          </p>
          <button className="chat-toggle" onClick={() => onRegenerate(turn)}>
            <RefreshCw size={13} aria-hidden="true" />
            Run it again
          </button>
        </div>
      )}

      {turn.status === 'answered' && (
        <div className="chat-answer">
          <div className="chat-answer-head">
            <span className={`verdict ${verdictTone(turn.verification_verdict)}`}>
              {String(turn.verification_verdict || 'VERIFIED').toUpperCase()} · {turn.confidence}% grounded
            </span>
            {turn.privacy_shield?.has_redactions && (
              <span className="pill pill-accent">
                Zero-Trust Shield · {turn.privacy_shield.redactions_count} redacted
              </span>
            )}
          </div>

          <div className="chat-summary" dangerouslySetInnerHTML={{ __html: formatMarkdown(summary) }} />

          <button className="chat-toggle" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
            <ChevronRight size={13} aria-hidden="true" />
            {expanded ? 'Hide the detailed answer' : 'Show the detailed answer'}
          </button>

          {expanded && (
            <div className="chat-detail">
              <div className="response-doc" dangerouslySetInnerHTML={{ __html: answerHtml }} />
            </div>
          )}

          <div className="chat-actions">
            <button className="chat-action" onClick={copy}>
              <Copy size={13} aria-hidden="true" />
              {copied ? 'Copied' : 'Copy answer'}
            </button>
            <button className="chat-action" onClick={() => onRegenerate(turn)}>
              <RefreshCw size={13} aria-hidden="true" />
              Regenerate
            </button>
            {onFollowUp && turn.sources?.length > 0 && (
              <button
                className="chat-action"
                onClick={() => onFollowUp(`What does the "${turn.sources[0].title}" document say about this?`)}
              >
                Ask about {turn.sources[0].title.slice(0, 28)}
                {turn.sources[0].title.length > 28 ? '…' : ''}
              </button>
            )}
          </div>
        </div>
      )}
    </article>
  );
});

export default ChatTurn;
