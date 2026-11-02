/** A share as a short phrase, or nothing when there's no base. */
export const share = (part: number, whole: number, what: string) => (whole ? `${Math.round((part / whole) * 100)}% ${what}`.trim() : "");

/** "1 deal", "3 deals". */
export const many = (count: number, noun: string, nouns = `${noun}s`) => `${count.toLocaleString()} ${count === 1 ? noun : nouns}`;
