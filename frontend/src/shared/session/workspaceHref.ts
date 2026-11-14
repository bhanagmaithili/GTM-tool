import { pathIn, workingIn, workspaceOfPath } from "./workspace";

/**
 * A link that opens a person's page in a NEW tab. A fresh tab has no workspace yet, so a bare /prospects/<id> would open
 * in Sales; when the page the link sits on is a Partnerships page (or a shared page reached from Partnerships), point it
 * at the Partnerships path. Sales pages get the path back unchanged.
 */
export function workspaceHref(path: string): string {
  const here = typeof window === "undefined" ? "" : window.location.pathname;
  const page = workspaceOfPath(here);
  const partner = page === "partner" || (page === null && workingIn() === "partner");
  return partner ? pathIn("partner", path) : path;
}

export const personHref = (id: string, tab?: string): string => workspaceHref(`/prospects/${id}${tab ? `?tab=${tab}` : ""}`);

