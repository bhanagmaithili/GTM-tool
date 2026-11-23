export interface Quote { quote: string; prefix: string; suffix: string }

/** Where a comment's quote sits in the draft's text: the position of the occurrence whose text just before and after match the saved prefix and suffix (so a repeated phrase lands on the right one), else the first; -1 when the quote is no longer there ("text changed"). */
export function findQuote(text: string, q: Quote): number {
  const quote = q.quote;
  if (!quote) return -1;
  const hits: number[] = [];
  for (let i = text.indexOf(quote); i >= 0; i = text.indexOf(quote, i + 1)) hits.push(i);
  if (hits.length < 2) return hits[0] ?? -1;
  const score = (i: number) => (q.prefix && text.slice(Math.max(0, i - q.prefix.length), i) === q.prefix ? 1 : 0) + (q.suffix && text.slice(i + quote.length, i + quote.length + q.suffix.length) === q.suffix ? 1 : 0);
  return hits.reduce((best, i) => (score(i) > score(best) ? i : best), hits[0]);
}
