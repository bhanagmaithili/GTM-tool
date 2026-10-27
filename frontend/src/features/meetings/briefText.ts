/** Splitting the AI's markdown (briefs, briefings, demo stories) into titled sections a rep can scan. */

export interface Section {
  title: string;
  body: string;
}

/** Strips markdown emphasis, heading marks and stray bullets' bold, keeping the words. */
export function cleanLine(line: string): string {
  return line
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/__(.+?)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#+\s*/, "")
    .trim();
}

/**
 * Sections under "#", "##" or "###" headings, or "1. Heading" lines when
 * `numbered` is set (the demo story's format). Text before the first heading
 * goes under `fallback`. Empty sections are dropped.
 */
export function sectionsOf(text: string | null | undefined, { fallback = "Summary", numbered = false, limit = 12 } = {}): Section[] {
  if (!text?.trim()) return [];
  const sections: { title: string; lines: string[] }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || /^[-_*]{3,}$/.test(line)) continue;
    const heading = line.match(/^#{1,4}\s*(?:\d+\.\s*)?(.+)$/)?.[1] ?? (numbered ? line.match(/^\d+\.\s+(.+)$/)?.[1] : undefined);
    if (heading) {
      sections.push({ title: cleanLine(heading).replace(/[:\s]+$/, ""), lines: [] });
      continue;
    }
    if (!sections.length) sections.push({ title: fallback, lines: [] });
    sections[sections.length - 1].lines.push(line);
  }
  return sections
    .map((section) => ({ title: section.title, body: section.lines.join("\n").trim() }))
    .filter((section) => section.title && section.body)
    .slice(0, limit);
}

/** A body's lines as bullets when they're a list, else as one paragraph per line. */
export function bodyLines(body: string): { bullet: boolean; text: string }[] {
  return body
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const bullet = /^([-*•]|\d+[.)])\s+/.test(line);
      return { bullet, text: cleanLine(line.replace(/^([-*•]|\d+[.)])\s+/, "")) };
    });
}
