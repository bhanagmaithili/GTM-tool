/**
 * The stored form of a message, and the editor's. A message is kept as what the agents write and the sender reads: line
 * breaks, **bold**, [words](url), "- " and "1. " lists. The editor shows and edits that, so the stored form never changes.
 */

interface Mark {
  type: string;
  attrs?: { href?: string };
}

export interface DocNode {
  type: string;
  text?: string;
  marks?: Mark[];
  attrs?: { start?: number };
  content?: DocNode[];
}

const INLINE = /(\*\*[^*\n]+\*\*|\[[^\]\n]+\]\((?:https?:\/\/|mailto:)[^\s)]+\))/;
const LINK = /^\[([^\]\n]+)\]\(((?:https?:\/\/|mailto:)[^\s)]+)\)$/;
const BOLD = /^\*\*([^*\n]+)\*\*$/;
const BULLET = /^[-*•]\s+(.*)$/;
const NUMBER = /^(\d+)\.\s+(.*)$/;

function textNode(text: string, marks: Mark[]): DocNode {
  return marks.length ? { type: "text", text, marks } : { type: "text", text };
}

function inline(text: string, marks: Mark[] = []): DocNode[] {
  return text.split(INLINE).flatMap((part): DocNode[] => {
    if (!part) return [];
    const bold = BOLD.exec(part);
    if (bold) return inline(bold[1], [...marks, { type: "bold" }]);
    const link = LINK.exec(part);
    if (link) return [textNode(link[1], [...marks, { type: "link", attrs: { href: link[2] } }])];
    return [textNode(part, marks)];
  });
}

function paragraph(lines: string[]): DocNode {
  const content = lines.flatMap((line, index) => (index ? [{ type: "hardBreak" }, ...inline(line)] : inline(line)));
  return content.length ? { type: "paragraph", content } : { type: "paragraph" };
}

function listItem(text: string): DocNode {
  return { type: "listItem", content: [paragraph([text])] };
}

/** One block of lines, which a sentence and a list under it can share. */
function blocksOf(lines: string[]): DocNode[] {
  const blocks: DocNode[] = [];
  let words: string[] = [];
  const endWords = () => {
    if (words.length) blocks.push(paragraph(words));
    words = [];
  };
  for (const line of lines) {
    const bullet = BULLET.exec(line);
    const number = NUMBER.exec(line);
    const last = blocks[blocks.length - 1];
    if (bullet || number) {
      endWords();
      const type = bullet ? "bulletList" : "orderedList";
      const item = listItem((bullet ? bullet[1] : number?.[2]) ?? "");
      if (last?.type === type && words.length === 0) last.content?.push(item);
      else blocks.push(bullet ? { type, content: [item] } : { type, attrs: { start: Number(number?.[1]) }, content: [item] });
    } else {
      words.push(line);
    }
  }
  endWords();
  return blocks;
}

/** What the editor opens: a blank line starts a new paragraph, and a single line break stays one. */
export function toDoc(text: string | null | undefined): DocNode {
  const blocks = (text ?? "").replace(/\r\n?/g, "\n").split(/\n{2,}/).flatMap((block) => blocksOf(block.split("\n")));
  return { type: "doc", content: blocks.length ? blocks : [{ type: "paragraph" }] };
}

function linked(text: string, marks: Mark[]): string {
  const href = marks.find((mark) => mark.type === "link")?.attrs?.href;
  // A pasted address that links to itself is just the address, which every mail reader makes a link.
  return href && href !== text ? `[${text}](${href})` : text;
}

function inlineText(nodes: DocNode[] = []): string {
  let out = "";
  let bold = "";
  const endBold = () => {
    // The stars go around the words, so spaces at the edge stay outside and it still reads as bold.
    if (bold) out += bold.trim() ? `${/^\s*/.exec(bold)?.[0]}**${bold.trim()}**${/\s*$/.exec(bold)?.[0]}` : bold;
    bold = "";
  };
  for (const node of nodes) {
    if (node.type === "hardBreak") {
      endBold();
      out += "\n";
    } else if (node.marks?.some((mark) => mark.type === "bold")) {
      bold += linked(node.text ?? "", node.marks);
    } else {
      endBold();
      out += linked(node.text ?? "", node.marks ?? []);
    }
  }
  endBold();
  return out;
}

function items(list: DocNode, mark: (index: number) => string, start = 0): string[] {
  return (list.content ?? []).flatMap((item, index) =>
    (item.content ?? []).flatMap((child, childIndex) => {
      if (child.type === "bulletList" || child.type === "orderedList") return listLines(child);
      const words = inlineText(child.content).replace(/\n/g, " ");
      return childIndex === 0 ? [`${mark(start + index)} ${words}`] : [words];
    }),
  );
}

function listLines(list: DocNode): string[] {
  return list.type === "orderedList" ? items(list, (index) => `${index}.`, list.attrs?.start ?? 1) : items(list, () => "-");
}

/** What's kept when the editor changes. Empty paragraphs don't add up to more than one blank line. */
export function fromDoc(doc: DocNode): string {
  return (doc.content ?? [])
    .map((block) => (block.type === "bulletList" || block.type === "orderedList" ? listLines(block).join("\n") : inlineText(block.content)))
    .join("\n\n")
    .replace(/\n{3,}/g, "\n\n")
    .trimEnd();
}

/** What a plain text email, or Gmail's compose window, can carry. The same as the sender's plain part. */
export function plainMessage(text: string): string {
  return text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, words: string, url: string) => (words.trim() === url ? url : `${words} (${url})`)).replace(/\*\*([^*\n]+)\*\*/g, "$1");
}
