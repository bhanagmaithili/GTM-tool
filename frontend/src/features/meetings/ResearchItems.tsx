import { ExternalLink } from "lucide-react";

import type { Item } from "./research";

export function Items({ items }: { items: Item[] }) {
  return (
    <ul className="divide-y divide-line-subtle rounded-lg border border-line">
      {items.map((item, index) => (
        <li key={`${item.title}-${index}`} className="px-3 py-2 text-sm">
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              {item.url ? (
                <a href={item.url} target="_blank" rel="noreferrer" className="font-medium text-fg hover:underline">
                  {item.title || item.snippet}
                </a>
              ) : (
                <span className="font-medium text-fg">{item.title || item.snippet}</span>
              )}
              {item.title && item.snippet ? <p className="line-clamp-2 text-fg-muted">{item.snippet}</p> : null}
            </div>
            {item.meta ? <span className="shrink-0 text-xs text-fg-subtle">{item.meta}</span> : null}
            {item.url ? <ExternalLink aria-hidden className="mt-0.5 size-3 shrink-0 text-fg-subtle" /> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Bullets({ lines }: { lines: string[] }) {
  return (
    <ul className="ml-4 list-disc space-y-1 text-sm text-fg">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}
