import {
  SETTINGS_INDEX,
  type SettingsIndexEntry,
} from "./settingsIndex.generated";
import { searchSections, type SectionInfo } from "./sections";

/** One thing a settings search can open: a whole section, a sub-section (card) or a single setting. */
export interface SettingsHit {
  key: string;
  section: SectionInfo;
  kind: "section" | "card" | "row";
  title: string;
  /** The sub-section a setting sits in. */
  card?: string;
  help?: string;
  /** The `data-setting` to scroll to; none for a whole section. */
  anchor?: string;
}

export function settingsUrl(
  hit: Pick<SettingsHit, "section" | "anchor">,
): string {
  return `/settings/${hit.section.key}${hit.anchor ? `?find=${encodeURIComponent(hit.anchor)}` : ""}`;
}

const words = (query: string) =>
  query.toLowerCase().split(/\s+/).filter(Boolean);
const has = (text: string, all: string[]) =>
  all.every((word) => text.includes(word));

/**
 * Every section, sub-section and setting that matches, for the sections the person may open (`visible`).
 * Titles rank first, then help text; sections before sub-sections before settings on a tie.
 */
export function searchSettings(
  visible: SectionInfo[],
  query: string,
  limit = 40,
  index: SettingsIndexEntry[] = SETTINGS_INDEX,
): SettingsHit[] {
  const all = words(query);
  const open = new Map(
    visible.map((section) => [section.key as string, section]),
  );
  const scored: { hit: SettingsHit; score: number }[] = [];
  for (const section of searchSections(visible, query)) {
    const label = section.label.toLowerCase();
    scored.push({
      hit: {
        key: `s:${section.key}`,
        section,
        kind: "section",
        title: section.label,
        help: section.summary,
      },
      score: all.length && has(label, all) ? 0 : 3,
    });
  }
  for (const entry of index) {
    const section = open.get(entry.section);
    if (!section) continue;
    const title = entry.title.toLowerCase();
    const context = `${title} ${(entry.card ?? "").toLowerCase()} ${section.label.toLowerCase()}`;
    const text = `${context} ${(entry.help ?? "").toLowerCase()}`;
    if (all.length && !has(text, all)) continue;
    const score = has(title, all) ? 1 : has(context, all) ? 2 : 4;
    scored.push({
      hit: {
        key: `${entry.kind}:${entry.section}:${entry.card ?? ""}:${entry.anchor}`,
        section,
        kind: entry.kind,
        title: entry.title,
        card: entry.card,
        help: entry.help,
        anchor: entry.anchor,
      },
      score: score + (entry.kind === "row" ? 0.5 : 0),
    });
  }
  return scored
    .sort((a, b) => a.score - b.score)
    .map((item) => item.hit)
    .slice(0, limit);
}
