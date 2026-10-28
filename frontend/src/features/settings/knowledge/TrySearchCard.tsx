import { Search } from "lucide-react";
import { useState } from "react";

import { useSearchKnowledgeSources } from "@/shared/api/generated/knowledge/knowledge";
import { EmptyState, SearchInput, Skeleton } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";

/** Ask what Zippy would find: the passages it reads for a question, from the sources your role's Zippy uses. */
export function TrySearchCard() {
  const [query, setQuery] = useState("");
  const asked = query.trim();
  const hits = useSearchKnowledgeSources({ q: asked, limit: 5 }, { query: { enabled: asked.length >= 3 } });
  return (
    <SettingsCard
      title="Try what Zippy finds"
      icon={<Search aria-hidden className="size-4 text-fg-muted" />}
      description="Type a question a rep might ask. These are the passages Zippy would read to answer it."
    >
      <div className="px-4 py-3">
        <SearchInput value={query} onChange={setQuery} placeholder="What counts as a qualified meeting?" aria-label="Search team knowledge" />
      </div>
      {asked.length < 3 ? null : hits.isLoading ? (
        <Skeleton className="mx-4 mb-3 h-20" />
      ) : hits.data?.length ? (
        <ul className="divide-y divide-line-subtle border-t border-line-subtle">
          {hits.data.map((hit, index) => (
            <li key={`${hit.source_id}-${index}`} className="px-4 py-2.5">
              <p className="text-xs font-medium text-fg">
                {hit.title}
                {hit.heading ? <span className="font-normal text-fg-muted"> · {hit.heading}</span> : null}
              </p>
              <p className="mt-0.5 line-clamp-3 text-xs text-fg-muted">{hit.text}</p>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState className="py-6" title="Nothing matches" description="Zippy would say team knowledge doesn't cover this. Add the document that does." />
      )}
    </SettingsCard>
  );
}
