import { useCallback, useEffect, useState } from 'react';

const STORE_KEY = 'daikn_conversations';

/**
 * The conversation list.
 *
 * Today the transcripts live in the browser (sessionStorage) — the backend
 * is stateless. The shape matches the API the backend will add (see
 * MISSING.md, item 3), so swapping the store for `GET /api/sessions` is a
 * change of one function, not of the UI.
 */
// One store per account: two people using the same browser must not see
// each other's transcripts.
const storeKey = (username) => `${STORE_KEY}:${username || 'anonymous'}`;

const readStore = (key) => {
  try {
    return JSON.parse(sessionStorage.getItem(key) || '[]');
  } catch {
    return [];
  }
};

// A title is a phrase, not a cut-off string.
const titleOf = (question) => {
  const text = String(question || '').trim();
  if (text.length <= 52) return text;
  const cut = text.slice(0, 52);
  const space = cut.lastIndexOf(' ');
  return `${(space > 24 ? cut.slice(0, space) : cut).trim()}\u2026`;
};

const writeStore = (key, conversations) => {
  try {
    sessionStorage.setItem(key, JSON.stringify(conversations));
  } catch {
    // A full quota should never take the app down.
  }
};

export function useConversations(username) {
  const key = storeKey(username);
  const [conversations, setConversations] = useState(() => readStore(key));
  const [activeId, setActiveId] = useState(() => readStore(key)[0]?.id || null);
  const [seenKey, setSeenKey] = useState(key);

  // Signing in as somebody else in the same tab starts from their own
  // history, not from the last person's.
  if (seenKey !== key) {
    const next = readStore(key);
    setSeenKey(key);
    setConversations(next);
    setActiveId(next[0]?.id || null);
  }

  useEffect(() => {
    if (seenKey !== key) return; // still switching accounts
    writeStore(key, conversations);
  }, [key, seenKey, conversations]);

  const active = conversations.find((conversation) => conversation.id === activeId) || null;

  const newConversation = useCallback(() => {
    const conversation = {
      id: `local-${Date.now()}`,
      title: 'New conversation',
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
      turns: [],
    };
    setConversations((list) => [conversation, ...list]);
    setActiveId(conversation.id);
    return conversation.id;
  }, []);

  const appendTurn = useCallback((conversationId, turn) => {
    setConversations((list) =>
      list.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              title:
                conversation.turns.length === 0
                  ? titleOf(turn.question)
                  : conversation.title,
              updatedAt: new Date().toISOString(),
              turns: [...conversation.turns, turn],
            }
          : conversation
      )
    );
  }, []);

  const updateTurn = useCallback((conversationId, turnId, patch) => {
    setConversations((list) =>
      list.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              turns: conversation.turns.map((turn) => (turn.id === turnId ? { ...turn, ...patch } : turn)),
            }
          : conversation
      )
    );
  }, []);

  const removeConversation = useCallback((conversationId) => {
    setConversations((list) => list.filter((conversation) => conversation.id !== conversationId));
    setActiveId((id) => (id === conversationId ? null : id));
  }, []);

  return {
    conversations,
    active,
    activeId,
    setActiveId,
    newConversation,
    appendTurn,
    updateTurn,
    removeConversation,
  };
}
