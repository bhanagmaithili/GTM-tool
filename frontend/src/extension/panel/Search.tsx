import { useQuery } from "@tanstack/react-query";

import { preferRebuilt } from "@/app/shell/nav";
import { globalSearch } from "@/shared/api/legacy";
import { Card, CardHeader, Spinner } from "@/shared/ui";
import { CRM_URL } from "../config";

/** What the toolbar search finds, grouped as the CRM's command palette groups it; each opens in the CRM. */
export function SearchResults({ q }: { q: string }) {
  const results = useQuery({ queryKey: ["extension-search", q], queryFn: ({ signal }) => globalSearch(q, signal), staleTime: 30_000 });
  if (results.isLoading) return <Spinner />;
  const sections = (results.data?.sections ?? []).filter((section) => section.items.length);
  if (!sections.length) return <p className="text-sm text-fg-muted">{`Nothing matches “${q}”.`}</p>;
  return (
    <div className="flex flex-col gap-4">
      {sections.map((section) => (
        <Card key={section.key}>
          <CardHeader title={section.label} />
          <ul className="flex flex-col py-1">
            {section.items.slice(0, 6).map((item) => (
              <li key={`${section.key}:${item.id}`}>
                <a href={`${CRM_URL}${preferRebuilt(item.link)}`} target="_blank" rel="noreferrer" className="block px-4 py-1.5 hover:bg-surface-hover">
                  <span className="block truncate text-sm text-fg">{item.title}</span>
                  {item.subtitle ? <span className="block truncate text-xs text-fg-muted">{item.subtitle}</span> : null}
                </a>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </div>
  );
}
