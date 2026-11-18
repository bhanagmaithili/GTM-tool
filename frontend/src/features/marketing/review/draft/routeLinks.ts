/** The agent sometimes writes a link to a route NAME (/demo_request, demo_request, #demo_request) instead of an address. That is not a page of ours, so a reader of the Preview
 * should not see a link that goes nowhere: the words stay, the link goes. (The website write turns it into the admin's address, or takes it off, on the server.) This only changes what is drawn. */
const ROUTE_NAMES = new Set(["demo_request"]);

/** True when a link target is one of the route names: any case, a leading / or #, a trailing /, a query, spaces or <> around it. */
export const isRouteName = (target: string): boolean => {
  const name = (target ?? "").trim().replace(/^<|>$/g, "").replace(/^[/#]+/, "").split(/[?#]/)[0].replace(/\/+$/, "");
  return ROUTE_NAMES.has(name.toLowerCase().replace(/[\s-]+/g, "_"));
};

const MARKDOWN_LINK = /\[([^\]\n]*)\]\(\s*<?([^)\s>]*)>?(?:\s+"[^"\n]*")?\s*\)/g;
const HTML_LINK = /<a\s[^>]*?href\s*=\s*["']([^"']*)["'][^>]*>([\s\S]*?)<\/a>/gi;

export const dropRouteLinks = (value: string): string =>
  value && (value.includes("](") || /<a\s/i.test(value))
    ? value.replace(MARKDOWN_LINK, (whole, label: string, target: string) => (isRouteName(target) ? label : whole)).replace(HTML_LINK, (whole, target: string, label: string) => (isRouteName(target) ? label : whole))
    : value;
