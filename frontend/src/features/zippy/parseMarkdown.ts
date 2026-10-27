/**
 * The small slice of Markdown Zippy writes (paragraphs, headings, lists, tables,
 * bold, italics, code and links), parsed into a tree that's rendered as React
 * elements. No HTML is ever injected, so model output can't run anything.
 */

export type Inline =
  | { kind: "text"; text: string }
  | { kind: "bold"; children: Inline[] }
  | { kind: "italic"; children: Inline[] }
  | { kind: "code"; text: string }
  | { kind: "link"; href: string; children: Inline[] };

export type Block =
  | { kind: "p"; lines: Inline[][] }
  | { kind: "h"; inline: Inline[] }
  | { kind: "ul" | "ol"; items: Inline[][] }
  | { kind: "table"; head: Inline[][]; rows: Inline[][][] }
  | { kind: "code"; text: string }
  | { kind: "quote"; lines: Inline[][] };

const WORD = /[\p{L}\p{N}]/u;

export function parseInline(source: string): Inline[] {
  const out: Inline[] = [];
  let text = "";
  const flush = () => {
    if (text) out.push({ kind: "text", text });
    text = "";
  };
  let i = 0;
  while (i < source.length) {
    const rest = source.slice(i);
    let match: RegExpExecArray | null = null;
    if (rest.startsWith("**") && (match = /^\*\*(.+?)\*\*/s.exec(rest))) {
      flush();
      out.push({ kind: "bold", children: parseInline(match[1]) });
    } else if (rest[0] === "`" && (match = /^`([^`]+)`/.exec(rest))) {
      flush();
      out.push({ kind: "code", text: match[1] });
    } else if (rest[0] === "[" && (match = /^\[([^\]]+)\]\(([^)\s]+)\)/.exec(rest))) {
      flush();
      out.push({ kind: "link", href: match[2], children: parseInline(match[1]) });
    } else if ((rest[0] === "*" || rest[0] === "_") && !WORD.test(source[i - 1] ?? "") && (match = /^([*_])(?!\s)(.+?)(?<!\s)\1(?![*_\p{L}\p{N}])/u.exec(rest))) {
      flush();
      out.push({ kind: "italic", children: parseInline(match[2]) });
    }
    if (match) {
      i += match[0].length;
    } else {
      text += rest[0];
      i += 1;
    }
  }
  flush();
  return out;
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => parseInline(cell.trim()));

export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (line.trim().startsWith("```")) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) body.push(lines[i++]);
      blocks.push({ kind: "code", text: body.join("\n") });
      i += 1;
      continue;
    }
    const heading = /^#{1,4}\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push({ kind: "h", inline: parseInline(heading[1]) });
      i += 1;
      continue;
    }
    if (line.trim().startsWith("|") && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] ?? "")) {
      const head = cells(line);
      const rows: Inline[][][] = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]));
      blocks.push({ kind: "table", head, rows });
      continue;
    }
    const bullet = /^\s*[-*•]\s+/;
    const number = /^\s*\d+[.)]\s+/;
    if (bullet.test(line) || number.test(line)) {
      const pattern = bullet.test(line) ? bullet : number;
      const items: Inline[][] = [];
      while (i < lines.length && pattern.test(lines[i])) items.push(parseInline(lines[i++].replace(pattern, "")));
      blocks.push({ kind: pattern === bullet ? "ul" : "ol", items });
      continue;
    }
    const group: Inline[][] = [];
    const quote = line.startsWith(">");
    while (i < lines.length && lines[i].trim() && lines[i].startsWith(">") === quote && !/^#{1,4}\s/.test(lines[i]) && !bullet.test(lines[i]) && !number.test(lines[i])) {
      group.push(parseInline(quote ? lines[i].replace(/^>\s?/, "") : lines[i]));
      i += 1;
    }
    blocks.push(quote ? { kind: "quote", lines: group } : { kind: "p", lines: group });
  }
  return blocks;
}

/** The text of an answer without Markdown, for copying. */
export function plainText(source: string): string {
  return source
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/`([^`]+)`/g, "$1");
}
