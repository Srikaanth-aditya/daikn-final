/**
 * Markdown + escaping for backend answers.
 *
 * Ported from the previous frontend: content is escaped first, then a small
 * set of markdown rules are applied, and the Zero-Trust redacted pills the
 * backend injects are protected from escaping so they keep their markup.
 */

function escapeHTML(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

export function formatMarkdown(text) {
  if (!text) return '';

  const pills = [];
  let tokenized = text.replace(/<span class="redacted-pill"[\s\S]*?<\/span>/g, (match) => {
    const placeholder = `___REDACTED_PILL_${pills.length}___`;
    pills.push(match);
    return placeholder;
  });

  let out = escapeHTML(tokenized);

  out = out.replace(/^### (.*?)$/gm, '<h4>$1</h4>');
  out = out.replace(/^## (.*?)$/gm, '<h3>$1</h3>');
  out = out.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/\*(.*?)\*/g, '<em>$1</em>');
  out = out.replace(/^• (.*?)$/gm, '<li class="bullet-item">$1</li>');
  out = out.replace(/^- (.*?)$/gm, '<li class="bullet-item">$1</li>');
  out = out.replace(/\n\n/g, '<br><br>');

  pills.forEach((pillHtml, idx) => {
    out = out.replace(`___REDACTED_PILL_${idx}___`, pillHtml);
  });

  return out;
}

/**
 * The lead of an answer — used as the summary when the API does not send one
 * yet (see MISSING.md, item 1). The first paragraph, cut to a couple of
 * sentences so the summary stays a summary.
 */
export function firstParagraph(text) {
  if (!text) return '';
  const block = String(text)
    .split(/\n\s*\n/)
    .map((part) => part.trim())
    .find((part) => part && !part.startsWith('#'));
  if (!block) return String(text).trim().slice(0, 240);

  const clean = block.replace(/^[-*•]\s*/gm, '').replace(/\s+/g, ' ').trim();
  if (clean.length <= 320) return clean;

  const sentences = clean.match(/[^.!?]+[.!?]+/g) || [clean];
  let out = '';
  for (const sentence of sentences) {
    if ((out + sentence).length > 320) break;
    out += sentence;
  }
  return (out || sentences[0] || clean).trim();
}

