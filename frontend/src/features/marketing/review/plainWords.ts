/** Whether this draft has Markdown marks (bold, a heading, a list, a link, code) and is words rather than a JSON body: only then is it shown rendered; plain text stays in its box. */
export const isWords = (text: string) => !!text.trim() && !/^\s*[[{]/.test(text) && /\*\*|__|^#{1,6}\s|^\s*[-*]\s|^\s*\d+\.\s|\[[^\]]+\]\([^)]*\)|`/m.test(text);
