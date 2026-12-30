/** Small formatting helpers — every figure in the app is tabular. */

export const formatNumber = (value) =>
  typeof value === 'number' ? value.toLocaleString('en-US') : (value ?? '—');

export const formatTime = (value) => {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
};

export const formatDate = (value) => {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString('en-CA');
};

export const initials = (name = '') =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || '')
    .join('') || '—';

export const relativeTime = (value) => {
  if (!value) return '';
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return '';
  const minutes = Math.round((Date.now() - then) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(then).toLocaleDateString('en-CA');
};

/**
 * The newest exchange first.
 *
 * The conversation and the evaluation index must agree on which query is the
 * latest, so both sort by when the question was asked, not by where the turn
 * happens to sit in the store.
 */
export const newestFirst = (turns = []) =>
  [...turns].reverse().sort((a, b) =>
    String(b.askedAt || '').localeCompare(String(a.askedAt || ''))
  );

export const dayGroup = (value) => {
  if (!value) return 'Earlier';
  const then = new Date(value);
  if (Number.isNaN(then.getTime())) return 'Earlier';
  const today = new Date();
  const startOfToday = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  const day = 86400000;
  if (then.getTime() >= startOfToday) return 'Today';
  if (then.getTime() >= startOfToday - day) return 'Yesterday';
  if (then.getTime() >= startOfToday - 7 * day) return 'This week';
  return 'Earlier';
};
