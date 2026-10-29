/**
 * What a LinkedIn page shows, read from the page itself. LinkedIn renames its classes and reshuffles its markup
 * often (in 2026 a profile's name is an h2 with scrambled classes, and the "Current company" label is gone), so this
 * leans on what changes least: the address, the page title ("Jane Doe | LinkedIn", "Job | Company | LinkedIn"), and
 * the order of the text in a profile's top section. Older markup is still read when it's there. Anything it can't
 * find is left out, and the popup asks the rep instead.
 */
import type { PageContext } from "../messages";

const clean = (value: string | null | undefined) => value?.replace(/\s+/g, " ").trim() || undefined;
const text = (el: Element | null | undefined) => clean(el?.textContent);
const PRONOUNS = /^(he|she|they|ze|xe)\s*\/\s*\w+(\s*\/\s*\w+)?$/i;

/** linkedin.com/in/<handle>, without the query or the trailing path, as the CRM stores it. */
export function profileUrl(href: string): string | undefined {
  const match = /^https:\/\/[^/]*linkedin\.com\/in\/([^/?#]+)/i.exec(href);
  return match ? `https://www.linkedin.com/in/${match[1]}` : undefined;
}

/** The page title's parts: "(3) Jane Doe | LinkedIn" is ["Jane Doe"], "Job | Acme | LinkedIn" is ["Job", "Acme"]. */
export function titleParts(title: string): string[] {
  const parts = title.replace(/^\(\d+\+?\)\s*/, "").split(" | ").map((part) => part.trim()).filter(Boolean);
  if (parts[parts.length - 1]?.toLowerCase() === "linkedin") parts.pop();
  return parts;
}

function heading(doc: Document): string | undefined {
  return text(doc.querySelector("main h1")) ?? text(doc.querySelector("h1"));
}

/** The leaf text of an element, in reading order. */
function lines(root: Element): string[] {
  return Array.from(root.querySelectorAll("*"))
    .filter((el) => !el.children.length && !["SCRIPT", "STYLE", "BUTTON"].includes(el.tagName))
    .map((el) => text(el))
    .filter((line): line is string => Boolean(line));
}

/** The profile's top section: the one whose heading is the name (the sticky header and menus repeat it in plain text). */
function topCard(doc: Document, name: string): Element | undefined {
  const named = (selector: string) => Array.from(doc.querySelectorAll(selector)).find((el) => text(el) === name);
  const holder = named("h1, h2") ?? named("p, span");
  return holder?.closest("section") ?? holder?.parentElement?.parentElement?.parentElement ?? undefined;
}

/** "Growth Engineer @ Beacon | …" or "VP Sales at Acme": the company a headline names, if it names one. */
export function companyFromHeadline(headline: string | undefined): string | undefined {
  const match = /(?:@|\bat\b)\s*([^|,·•]+)/i.exec(headline ?? "");
  return clean(match?.[1]);
}

/** Headline and current company, from the top section's text: name, pronouns, headline, then "Company · School". */
function profileLines(doc: Document, name: string): { headline?: string; company?: string } {
  const card = topCard(doc, name);
  if (!card) return {};
  const all = lines(card);
  const after = all.slice(all.indexOf(name) + 1).filter((line) => line !== "·" && !PRONOUNS.test(line));
  const headline = after.find((line) => /\p{L}/u.test(line) && line.length > 2 && line !== name);
  const rest = headline ? after.slice(after.indexOf(headline) + 1) : after;
  const pair = rest.find((line) => line.includes(" · ") && clean(line.split(" · ")[0]));
  return { headline, company: pair ? clean(pair.split(" · ")[0]) : companyFromHeadline(headline) };
}

/** The older top card said "Current company: Acme. Click to skip to experience card" for screen readers. */
function labelledCompany(doc: Document): string | undefined {
  for (const el of Array.from(doc.querySelectorAll("[aria-label]"))) {
    const match = /^Current company:\s*(.+?)(?:\.\s*Click.*)?$/i.exec(el.getAttribute("aria-label") ?? "");
    if (match) return match[1].trim();
  }
  return undefined;
}

/** linkedin.com/company/<handle>/, from any link to a company page: a full address or LinkedIn's own "/company/…" path. */
export function companyPageUrl(href: string | null | undefined): string | undefined {
  const match = /^(?:https?:\/\/[^/]*linkedin\.com)?\/company\/([^/?#]+)/i.exec(href ?? "");
  return match ? `https://www.linkedin.com/company/${match[1]}/` : undefined;
}

/** What a company page's About tab lists under a term ("Website", "Industry", "Company size", "Headquarters"). */
function term(doc: Document, name: string): Element | undefined {
  const dt = Array.from(doc.querySelectorAll("dt")).find((el) => text(el)?.toLowerCase() === name);
  return dt?.nextElementSibling ?? undefined;
}

function website(doc: Document): string | undefined {
  const dd = term(doc, "website");
  const value = dd?.querySelector("a[href]")?.getAttribute("href") ?? text(dd);
  return value && !/linkedin\.com/i.test(value) ? value : undefined;
}

/** The first line under a term: "10,001+ employees", not the "238,711 associated members" under it. */
const firstLine = (dd: Element | undefined) => (dd ? (lines(dd)[0] ?? text(dd)) : undefined);

/** The About tab's overview: the text under its "Overview" heading. */
function overview(doc: Document): string | undefined {
  const heading = Array.from(doc.querySelectorAll("h2, h3")).find((el) => text(el)?.toLowerCase() === "overview");
  const section = heading?.closest("section") ?? heading?.parentElement;
  const paragraph = section ? Array.from(section.querySelectorAll("p")).map((p) => text(p)).find((line) => line && line.length > 40) : undefined;
  return paragraph?.slice(0, 2000);
}

/** The current company's LinkedIn page, from the profile's "View company: Acme" links. */
function currentCompanyUrl(doc: Document, company: string | undefined): string | undefined {
  if (!company) return undefined;
  const labelled = Array.from(doc.querySelectorAll("[aria-label]")).find((el) => el.getAttribute("aria-label") === `View company: ${company}`);
  const link = labelled?.closest("a[href]") ?? labelled?.querySelector("a[href]") ?? Array.from(doc.querySelectorAll("a[href*='/company/']")).find((a) => text(a) === company);
  return companyPageUrl(link?.getAttribute("href"));
}

/** A job post's company: its company link, or "Company, Acme." for screen readers, or the page title. */
function jobCompany(doc: Document, fromTitle: string | undefined): string | undefined {
  const named = text(doc.querySelector("[class*='company-name'] a, [class*='company-name']"));
  if (named) return named;
  for (const el of Array.from(doc.querySelectorAll("[aria-label]"))) {
    const match = /^Company,\s*(.+?)\.?$/i.exec(el.getAttribute("aria-label") ?? "");
    if (match) return match[1].trim();
  }
  return text(Array.from(doc.querySelectorAll("main a[href*='/company/']")).find((a) => text(a) && !/followers/i.test(a.textContent ?? ""))) ?? fromTitle;
}

export function readPage(doc: Document = document, href: string = location.href): PageContext {
  const base = { url: href, title: doc.title };
  const parts = titleParts(doc.title);
  const profile = profileUrl(href);
  if (profile) {
    // The title is the name once the profile has loaded; until then it's just "LinkedIn".
    // Signed out, LinkedIn titles it "Jane Doe - VP Sales - Acme | LinkedIn"; the name comes first.
    const name = heading(doc) ?? (parts.length === 1 ? clean(parts[0].split(" - ")[0]) : undefined);
    const { headline, company: inText } = name ? profileLines(doc, name) : {};
    const company = labelledCompany(doc) ?? inText;
    return { ...base, kind: "profile", url: profile, name, headline, company, companyUrl: currentCompanyUrl(doc, company) };
  }
  const companyUrl = companyPageUrl(href);
  if (companyUrl) {
    return {
      ...base,
      kind: "company",
      company: heading(doc) ?? clean(parts[0]?.split(":")[0]),
      companyUrl,
      website: website(doc),
      industry: firstLine(term(doc, "industry")),
      size: firstLine(term(doc, "company size")),
      headquarters: firstLine(term(doc, "headquarters")),
      about: overview(doc),
    };
  }
  if (/linkedin\.com\/jobs\/(view\/\d+|.*[?&]currentJobId=\d+)/i.test(href)) {
    const single = /\/jobs\/view\/\d+/.test(href);
    return { ...base, kind: "job", jobTitle: heading(doc) ?? (single ? parts[0] : undefined), company: jobCompany(doc, single ? parts[1] : undefined) };
  }
  return { ...base, kind: "other" };
}
