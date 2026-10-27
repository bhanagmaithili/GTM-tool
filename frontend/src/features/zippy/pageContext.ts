import { useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";

import type { PageContext } from "@/shared/api/generated/model";

const ROUTES: { prefix: string; type: PageContext["type"]; query: string; label: (data: Record<string, unknown>) => unknown }[] = [
  { prefix: "/deals/", type: "deal", query: "/api/v2/deals/", label: (d) => d.name },
  { prefix: "/accounts/", type: "account", query: "/api/v2/accounts/", label: (d) => d.name },
  { prefix: "/prospects/", type: "prospect", query: "/api/v2/prospects/", label: (d) => d.name },
  { prefix: "/meetings/", type: "meeting", query: "/api/v2/meetings/", label: (d) => d.title },
];

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The record on screen, from the address, named from what the page already loaded. */
export function pageContextFor(pathname: string, labelOf: (key: string) => unknown): PageContext | null {
  for (const route of ROUTES) {
    if (!pathname.startsWith(route.prefix)) continue;
    const id = pathname.slice(route.prefix.length).split("/")[0];
    if (!UUID.test(id)) return null;
    const data = labelOf(`${route.query}${id}`);
    const label = data && typeof data === "object" ? route.label(data as Record<string, unknown>) : null;
    return { type: route.type, id, label: typeof label === "string" ? label : null };
  }
  return null;
}

export function usePageContext(): PageContext | null {
  const { pathname } = useLocation();
  const queryClient = useQueryClient();
  return pageContextFor(pathname, (key) => queryClient.getQueryData([key]));
}
