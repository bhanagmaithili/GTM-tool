import { useQuery } from "@tanstack/react-query";

import { words } from "./filters";

/**
 * The Sales Lifecycle SOP is a static document served beside the app (frontend/public/data-room),
 * not a database row: it has to be committed there to reach production. Its links are indexed here
 * so a search finds the templates it points to, by the stage they belong to.
 */
export const PLAYBOOK_PATH = "/data-room/index.html";

export interface PlaybookLink {
  title: string;
  url: string;
  /** The stage or appendix section the link sits under. */
  section: string;
  /** The section's anchor in the document, to open the playbook right there. */
  anchor: string | null;
}

export type Playbook = { status: "checking" } | { status: "missing" } | { status: "ok"; links: PlaybookLink[] };

// Leading emoji and symbols ("📞 Cold Call Playbook") and runs of spaces.
const tidy = (value: string | null | undefined) =>
  (value ?? "")
    .replace(/^[^\p{L}\p{N}]+/u, "")
    .replace(/\s+/g, " ")
    .trim();

export function parsePlaybook(html: string): PlaybookLink[] {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const links: PlaybookLink[] = [];
  const seen = new Set<string>();
  let part = 0;
  let partName = "";
  let section = "";
  doc.querySelectorAll("h1, h2, a[href]").forEach((node) => {
    if (node.tagName === "H1") {
      part += 1;
      partName =
        tidy(node.textContent)
          .split(/\s+[—–-]\s+/)
          .pop() ?? "";
      section = "";
      return;
    }
    if (node.tagName === "H2") {
      section = tidy(node.textContent);
      return;
    }
    const url = node.getAttribute("href") ?? "";
    const title = tidy(node.textContent);
    const label = part > 1 && partName ? (section ? `${partName} · ${section}` : partName) : section;
    if (!/^https?:\/\//i.test(url) || !title || seen.has(`${url} ${label}`)) return;
    seen.add(`${url} ${label}`);
    links.push({ title, url, section: label, anchor: node.closest("[id^='sec-']")?.id ?? null });
  });
  return links;
}

export function playbookMatches(links: PlaybookLink[], q: string): PlaybookLink[] {
  const terms = words(q);
  if (!terms.length) return [];
  return links.filter((link) => terms.every((term) => `${link.title} ${link.section}`.toLowerCase().includes(term)));
}

/** Loads the document once, and says when it isn't deployed (a 404, or the app's own page sent back in its place). */
export function usePlaybook(): Playbook {
  const query = useQuery({
    queryKey: ["data-room-playbook"],
    queryFn: async () => {
      const response = await fetch(PLAYBOOK_PATH, { cache: "no-store" });
      const html = response.ok ? await response.text() : "";
      return response.ok && !html.includes('<div id="root">') ? parsePlaybook(html) : null;
    },
    staleTime: 10 * 60_000,
    retry: false,
  });
  if (query.isLoading) return { status: "checking" };
  return query.data ? { status: "ok", links: query.data } : { status: "missing" };
}
