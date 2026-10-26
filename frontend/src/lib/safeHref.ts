/**
 * Turn a stored URL into something safe to put in an `href`.
 *
 * LinkedIn URLs, websites and Drive links come from reps, CSV imports,
 * enrichment vendors and Zippy's replies. A value like `javascript:…` used to
 * render as a clickable link that ran inside the CRM's origin — where the
 * session token lives in localStorage. Only web, mail and phone links survive;
 * anything else returns `undefined` so callers render plain text instead.
 */
const SAFE_SCHEMES = new Set(["http", "https", "mailto", "tel"]);

// Browsers drop tab/CR/LF anywhere in a URL and ignore leading control
// characters and spaces, so "java\tscript:" is still javascript:.
const STRIPPED_ANYWHERE = /[\t\r\n]/g;
// eslint-disable-next-line no-control-regex
const LEADING_JUNK = /^[\u0000- ]+/;
const SCHEME = /^([a-zA-Z][a-zA-Z0-9+.-]*):/;

export function safeHref(raw: string | null | undefined): string | undefined {
  if (!raw) return undefined;
  const value = raw.replace(STRIPPED_ANYWHERE, "").replace(LEADING_JUNK, "").trim();
  if (!value) return undefined;

  const match = SCHEME.exec(value);
  if (!match || match[1].includes(".")) {
    // In-app paths stay relative.
    if (value.startsWith("/") && !value.startsWith("//")) return value;
    // Imports store scheme-less values ("linkedin.com/in/jane"); without a
    // scheme the browser would resolve them against the current page.
    return value.startsWith("//") ? `https:${value}` : `https://${value}`;
  }
  return SAFE_SCHEMES.has(match[1].toLowerCase()) ? value : undefined;
}

/** True for links that should open in a new tab (absolute web URLs). */
export function isExternalHref(href: string | undefined): boolean {
  return !!href && /^https?:\/\//i.test(href);
}
