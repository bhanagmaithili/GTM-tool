/**
 * What a LinkedIn page shows, read from the page itself. LinkedIn renames its classes often, so this leans on what
 * changes least: the address, the page's main heading, and the labels LinkedIn writes for screen readers. Anything
 * it can't find is left out, and the panel asks the rep instead.
 */
import type { PageContext } from "../messages";

const text = (el: Element | null | undefined) => el?.textContent?.replace(/\s+/g, " ").trim() || undefined;

/** linkedin.com/in/<handle>, without the query or the trailing path, as the CRM stores it. */
export function profileUrl(href: string): string | undefined {
  const match = /^https:\/\/[^/]*linkedin\.com\/in\/([^/?#]+)/i.exec(href);
  return match ? `https://www.linkedin.com/in/${match[1]}` : undefined;
}

function heading(doc: Document): string | undefined {
  return text(doc.querySelector("main h1")) ?? text(doc.querySelector("h1"));
}

/** "Current company: Acme. Click to skip to experience card" is on the profile's top card for screen readers. */
function currentCompany(doc: Document): string | undefined {
  for (const el of Array.from(doc.querySelectorAll("[aria-label]"))) {
    const label = el.getAttribute("aria-label") ?? "";
    const match = /^Current company:\s*(.+?)(?:\.\s*Click.*)?$/i.exec(label);
    if (match) return match[1].trim();
  }
  return undefined;
}

function headline(doc: Document, name: string | undefined): string | undefined {
  const h1 = doc.querySelector("main h1");
  const card = h1?.closest("section") ?? h1?.parentElement?.parentElement?.parentElement;
  const line = card?.querySelector(".text-body-medium");
  const value = text(line);
  return value && value !== name ? value : undefined;
}

/** A company page's About section lists its website under a "Website" term. */
function website(doc: Document): string | undefined {
  for (const dt of Array.from(doc.querySelectorAll("dt"))) {
    if (text(dt)?.toLowerCase() !== "website") continue;
    const link = dt.nextElementSibling?.querySelector("a[href]") ?? dt.nextElementSibling;
    const value = link?.getAttribute?.("href") ?? text(link);
    if (value && !/linkedin\.com/i.test(value)) return value;
  }
  return undefined;
}

function jobCompany(doc: Document): string | undefined {
  const named = doc.querySelector("[class*='company-name'] a, [class*='company-name']");
  if (named) return text(named);
  const link = Array.from(doc.querySelectorAll("main a[href*='/company/']")).find((a) => text(a));
  return text(link);
}

export function readPage(doc: Document = document, href: string = location.href): PageContext {
  const base = { url: href, title: doc.title };
  const profile = profileUrl(href);
  if (profile) {
    const name = heading(doc);
    return { ...base, kind: "profile", url: profile, name, headline: headline(doc, name), company: currentCompany(doc) };
  }
  if (/linkedin\.com\/company\/[^/?#]+/i.test(href)) {
    return { ...base, kind: "company", company: heading(doc), website: website(doc) };
  }
  if (/linkedin\.com\/jobs\/(view\/\d+|.*[?&]currentJobId=\d+)/i.test(href)) {
    return { ...base, kind: "job", jobTitle: heading(doc), company: jobCompany(doc) };
  }
  return { ...base, kind: "other" };
}
