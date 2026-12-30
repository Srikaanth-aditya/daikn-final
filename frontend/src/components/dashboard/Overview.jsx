import { useEffect, useRef, useState } from 'react';
import { api } from '../../api';
import ChatTurn from './ChatTurn';
import Composer from './Composer';

const SUGGESTIONS = [
  { label: 'Sick leave policy', text: 'What are the rules regarding annual sick leave and medical certificates?' },
  { label: 'WFH stipend', text: 'What is the home office allowance and remote work internet stipend?' },
  { label: 'P0 outage DR SOP', text: 'What are the RTO and RPO objectives for a P0 outage and what AWS region is secondary failover?' },
  { label: 'Travel per diem', text: 'What is the per diem travel allowance for domestic and international trips?' },
  { label: 'Q3 financials', text: 'What is our Q3 EBITDA margin and total revenue?' },
];

const STAGE_SEQUENCE = [
  ['intent', 'Analyzing intent and routing nodes…'],
  ['retrieval', 'Searching authorized collections…'],
  ['synthesis', 'Synthesizing the grounded answer…'],
  ['verification', 'Verifying claims against sources…'],
];

/**
 * The Reasoning Cockpit: the reasoning graph, the conversation, and the
 * composer. Turns live in the conversation store (App); this owns the
 * lifecycle of a single query.
 */
export default function Overview({
  user,
  graphApi,
  apiRef,
  onStage,
  turns,
  onAppendTurn,
  onUpdateTurn,
  onNewConversation,
}) {
  const [input, setInput] = useState('');
  const [running, setRunning] = useState(false);
  const abortRef = useRef(null);
  const timerRef = useRef(null);
  const scrollRef = useRef(null);
  const conversationRef = useRef(null);
  const turnRefs = useRef({});

  useEffect(() => () => {
    clearTimeout(timerRef.current);
    abortRef.current?.abort();
  }, []);

  // The evaluation rail calls this to bring a turn into view.
  useEffect(() => {
    if (!apiRef) return undefined;
    apiRef.current = {
      scrollToTurn: (turnId) => {
        const el = turnRefs.current[turnId];
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      },
    };
    return () => {
      apiRef.current = null;
    };
  }, [apiRef]);

  const ask = async (text) => {
    const question = (text ?? input).trim();
    if (!question || running) return;

    const turn = {
      id: `turn-${Date.now()}`,
      question,
      status: 'running',
      askedAt: new Date().toISOString(),
      stageLabel: STAGE_SEQUENCE[0][1],
    };
    conversationRef.current = onAppendTurn(turn) || conversationRef.current;
    setInput('');
    setRunning(true);

    // The stage walk drives the pipeline in the masthead; the counts in the
    // evaluation rail are the real ones, and they arrive with the answer.
    const graph = graphApi.current;
    graph?.reset();
    let step = 0;
    const advance = () => {
      const [id, label] = STAGE_SEQUENCE[step % STAGE_SEQUENCE.length];
      onStage?.({ id, state: 'running' });
      onUpdateTurn(conversationRef.current, turn.id, { stageLabel: label });
      step += 1;
    };
    advance();
    timerRef.current = setInterval(advance, 1100);

    const controller = new AbortController();
    abortRef.current = controller;
    const startedAt = performance.now();

    try {
      const data = await api.query(question, { signal: controller.signal });
      clearInterval(timerRef.current);
      onUpdateTurn(conversationRef.current, turn.id, {
        status: 'answered',
        answer: data.answer,
        summary: data.summary || null,
        sources: data.sources || [],
        telemetry: data.telemetry || {},
        confidence: data.confidence ?? null,
        verification_verdict: data.verification_verdict || null,
        verification_reasoning: data.verification_reasoning || null,
        privacy_shield: data.privacy_shield || null,
        role: data.role || null,
        elapsedMs: Math.round(performance.now() - startedAt),
      });
      onStage?.({ id: 'verification', state: 'done' });
    } catch (error) {
      clearInterval(timerRef.current);
      if (error.name === 'AbortError') {
        onUpdateTurn(conversationRef.current, turn.id, { status: 'stopped' });
      } else {
        onUpdateTurn(conversationRef.current, turn.id, { status: 'error', error: error.message });
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const stop = () => {
    clearInterval(timerRef.current);
    abortRef.current?.abort();
  };

  const regenerate = (turn) => ask(turn.question);

  const followUp = (text) => ask(text);

  // The transcript reads in time, oldest first — so the newest turn is at the
  // bottom, and that is where the view follows it.
  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length, running]);

  const suggestions = turns.length === 0 ? SUGGESTIONS : [];

  return (
    <>
      {/* the heading and the graph hold their place above the conversation;
          both share the conversation's measure so one left edge runs down
          the page */}
      {/* the page is named by the masthead; the heading would only take space */}
      <h1 className="sr-only">Query</h1>

      <div className="chat-scroll" ref={scrollRef}>
        {turns.length === 0 ? null : (
          <div className="chat">
            {turns.map((turn) => (
              <ChatTurn
                key={turn.id}
                ref={(el) => {
                  turnRefs.current[turn.id] = el;
                }}
                turn={turn}
                onRegenerate={regenerate}
                onFollowUp={followUp}
              />
            ))}
          </div>
        )}
      </div>

      <Composer
        value={input}
        onChange={setInput}
        onSubmit={() => ask()}
        onStop={stop}
        running={running}
        suggestions={suggestions}
        onSuggestion={(suggestion) => ask(suggestion.text)}
        onNew={onNewConversation}
        scopeLabel={
          user?.writable_departments?.length || user?.role === 'employee'
            ? 'Grounded across the nodes you are cleared to read'
            : 'Grounded across all authorized nodes'
        }
      />
    </>
  );
}
