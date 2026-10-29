import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { CitedClaim, ResearchSource } from "@/shared/api/generated/model";
import { Tooltip } from "@/shared/ui";
import { recordHref } from "./links";

const KIND_LABEL = { web: "On the web", crm: "In our CRM", knowledge: "Beacon knowledge" } as const;

export function SourceLink({ source, children, className }: { source: ResearchSource; children: ReactNode; className?: string }) {
  if (source.kind === "web" && source.url) {
    return (
      <a href={source.url} target="_blank" rel="noopener noreferrer" className={className}>
        {children}
      </a>
    );
  }
  const href = recordHref(source);
  return href ? (
    <Link to={href} className={className}>
      {children}
    </Link>
  ) : (
    <span className={className}>{children}</span>
  );
}

/** The sources a point rests on, as numbers that open them. */
export function Cites({ cites, sources }: { cites: number[]; sources: Map<number, ResearchSource> }) {
  if (!cites.length) return null;
  return (
    <span className="ml-0.5 inline-flex gap-0.5 align-super text-[0.65rem] leading-none">
      {cites.map((n) => {
        const source = sources.get(n);
        if (!source) return null;
        return (
          <Tooltip key={n} content={`${source.title}${source.domain ? ` · ${source.domain}` : ""}`}>
            <span>
              <SourceLink source={source} className="rounded-sm px-0.5 font-medium text-accent tabular-nums hover:bg-accent/10 hover:underline">
                {n}
              </SourceLink>
            </span>
          </Tooltip>
        );
      })}
    </span>
  );
}

export function Points({ claims, sources, empty }: { claims: CitedClaim[]; sources: Map<number, ResearchSource>; empty?: string }) {
  if (!claims.length) return empty ? <p className="text-sm text-fg-subtle">{empty}</p> : null;
  if (claims.length === 1) {
    return (
      <p className="text-sm text-fg">
        {claims[0].text}
        <Cites cites={claims[0].cites} sources={sources} />
      </p>
    );
  }
  return (
    <ul className="flex flex-col gap-1">
      {claims.map((claim, index) => (
        <li key={index} className="flex items-start gap-2 text-sm text-fg">
          <span aria-hidden className="mt-2 size-1 shrink-0 rounded-full bg-fg-subtle" />
          <span className="min-w-0 flex-1">
            {claim.text}
            <Cites cites={claim.cites} sources={sources} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Part({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1">
      <h3 className="flex items-center justify-between gap-2 text-xs font-medium text-fg-muted">
        {title}
        {action}
      </h3>
      {children}
    </section>
  );
}

export function Sources({ sources }: { sources: ResearchSource[] }) {
  const groups = (["web", "crm", "knowledge"] as const).map((kind) => [kind, sources.filter((s) => s.kind === kind)] as const).filter(([, list]) => list.length);
  return (
    <div className="flex flex-col gap-3">
      {groups.map(([kind, list]) => (
        <div key={kind}>
          <p className="mb-1 text-xs font-medium text-fg-muted">{KIND_LABEL[kind]}</p>
          <ol className="flex flex-col gap-1">
            {list.map((source) => (
              <li key={source.n} className="flex min-w-0 items-baseline gap-2 text-sm">
                <span className="w-5 shrink-0 text-right text-xs text-fg-subtle tabular-nums">{source.n}</span>
                <SourceLink source={source} className="min-w-0 truncate text-fg hover:underline">
                  {source.title}
                </SourceLink>
                {source.kind === "web" ? <ExternalLink aria-hidden className="size-3 shrink-0 text-fg-subtle" /> : null}
                <span className="ml-auto shrink-0 text-xs text-fg-subtle">{[source.domain, source.published].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </div>
  );
}
