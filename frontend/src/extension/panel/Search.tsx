import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { preferRebuilt } from "@/app/shell/nav";
import { globalSearch } from "@/shared/api/legacy";
import { useSearchDraft } from "@/shared/lib/useSearchDraft";
import { SearchInput, Spinner } from "@/shared/ui";
import { CRM_URL } from "../config";

/** Find an account, prospect or deal from any page; results open in the CRM. */
export function Search() {
  const [q, setQ] = useState("");
  const [draft, onDraft] = useSearchDraft(q, setQ);
  const results = useQuery({
    queryKey: ["extension-search", q],
    queryFn: ({ signal }) => globalSearch(q, signal),
    enabled: q.trim().length >= 2,
    staleTime: 30_000,
  });
  const sections = (results.data?.sections ?? []).filter((section) => section.items.length);
  return (
    <div className="flex flex-col gap-2">
      <SearchInput value={draft} onChange={onDraft} placeholder="Search accounts, prospects, deals" aria-label="Search the CRM" />
      {results.isFetching ? <Spinner /> : null}
      {sections.map((section) => (
        <div key={section.key} className="flex flex-col gap-1">
          <p className="text-[11px] font-semibold tracking-wide text-fg-muted uppercase">{section.label}</p>
          {section.items.slice(0, 5).map((item) => (
            <a key={`${section.key}:${item.id}`} href={`${CRM_URL}${preferRebuilt(item.link)}`} target="_blank" rel="noreferrer" className="rounded-md px-2 py-1 hover:bg-surface-hover">
              <span className="block truncate text-sm text-fg">{item.title}</span>
              {item.subtitle ? <span className="block truncate text-xs text-fg-muted">{item.subtitle}</span> : null}
            </a>
          ))}
        </div>
      ))}
      {q.trim().length >= 2 && results.isSuccess && !sections.length ? <p className="text-xs text-fg-muted">Nothing matches.</p> : null}
    </div>
  );
}
