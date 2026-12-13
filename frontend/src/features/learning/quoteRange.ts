// A PDF line break may be a space, newline or no separator in the indexed page.
// Always send the matching slice of the server's page back to the notes API.
export function findQuoteRange(text: string, quote: string) {
  const value = quote.trim();
  if (!value) return null;
  const exact = text.indexOf(value);
  if (exact >= 0) return { start: exact, end: exact + value.length };
  const compact = value.replace(/\s/g, "");
  const at = text.replace(/\s/g, "").indexOf(compact);
  if (at < 0) return null;
  let start = 0,
    count = 0;
  for (let i = 0; i < text.length; i++) {
    if (/\s/.test(text[i])) continue;
    if (count === at) start = i;
    if (++count === at + compact.length) return { start, end: i + 1 };
  }
  return null;
}
