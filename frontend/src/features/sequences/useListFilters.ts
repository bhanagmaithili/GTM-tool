import { useEffect, useState } from "react";

export type Scope = "all" | "mine" | "archived";
const KEY = "sequences.list";
const SCOPES: readonly string[] = ["all", "mine", "archived"];

function stored(): { scope: Scope; query: string } {
  try {
    const found = JSON.parse(window.sessionStorage.getItem(KEY) ?? "{}") as { scope?: string; query?: string };
    return { scope: SCOPES.includes(found.scope ?? "") ? (found.scope as Scope) : "all", query: typeof found.query === "string" ? found.query : "" };
  } catch {
    return { scope: "all", query: "" };
  }
}

/** The list's filter and search, kept for the browser tab, so coming back from a sequence finds the list as it was left. */
export function useListFilters() {
  const [scope, setScope] = useState<Scope>(() => stored().scope);
  const [query, setQuery] = useState(() => stored().query);
  useEffect(() => {
    try {
      window.sessionStorage.setItem(KEY, JSON.stringify({ scope, query }));
    } catch {
      // Private windows can refuse storage: the list still works, it just starts fresh next time.
    }
  }, [scope, query]);
  return { scope, setScope, query, setQuery };
}
