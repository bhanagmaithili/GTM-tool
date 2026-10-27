import { BookOpen, ExternalLink } from "lucide-react";

import { Button } from "@/shared/ui";
import type { PlaybookLink } from "./playbookLinks";

/** Search results from the sales playbook: the templates and guides it links, by the stage they belong to. */
export function PlaybookMatches({ links, onShow }: { links: PlaybookLink[]; onShow: (anchor: string | null) => void }) {
  if (!links.length) return null;
  return (
    <section aria-label="In the sales playbook" className="flex flex-col gap-2">
      <h2 className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-fg-muted uppercase">
        <BookOpen aria-hidden className="size-3.5" /> In the sales playbook · {links.length}
      </h2>
      <ul className="divide-y divide-line-subtle overflow-hidden rounded-lg border border-line">
        {links.slice(0, 12).map((link) => (
          <li key={`${link.url} ${link.section}`} className="flex items-center gap-3 px-3 py-2">
            <div className="min-w-0 flex-1">
              <a href={link.url} target="_blank" rel="noreferrer noopener" className="block truncate text-sm font-medium text-fg hover:underline">
                {link.title}
              </a>
              <p className="truncate text-xs text-fg-muted">{link.section || "Sales playbook"}</p>
            </div>
            <Button variant="ghost" size="sm" onClick={() => onShow(link.anchor)}>
              <span className="max-sm:hidden">Show in playbook</span>
              <BookOpen className="sm:hidden" aria-label="Show in playbook" />
            </Button>
            <Button variant="ghost" size="icon" aria-label={`Open ${link.title}`} onClick={() => window.open(link.url, "_blank", "noopener,noreferrer")}>
              <ExternalLink />
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
