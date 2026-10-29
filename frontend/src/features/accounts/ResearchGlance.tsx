import { Copy } from "lucide-react";

import { Cites, SourceLink } from "@/features/research/Citations";
import type { AccountResearchBrief, ResearchSource } from "@/shared/api/generated/model";
import { toast } from "@/shared/ui";

interface Props {
  brief: AccountResearchBrief;
  sources: Map<number, ResearchSource>;
}

/** The research in five lines, for the minute before reaching out: why now, how to open, who first, and what could stop it. */
export function ResearchGlance({ brief, sources }: Props) {
  const now = brief.why_now[0];
  const first = brief.approach.who_first[0];
  const person = first?.prospect ? sources.get(first.prospect) : undefined;
  const risk = brief.verdict.risks[0];
  if (!now && !brief.approach.opener && !first && !risk) return null;
  return (
    <dl className="grid gap-x-4 gap-y-2 rounded-lg border border-accent/30 bg-accent/5 px-3.5 py-3 text-sm sm:grid-cols-[7rem_1fr]">
      {now ? (
        <>
          <dt className="text-xs font-medium text-accent">Why now</dt>
          <dd className="text-fg">
            {now.text}
            <Cites cites={now.cites} sources={sources} />
          </dd>
        </>
      ) : null}
      {brief.approach.opener ? (
        <>
          <dt className="text-xs font-medium text-fg-muted">Open with</dt>
          <dd className="flex items-start gap-2 text-fg">
            <span className="min-w-0 flex-1">{brief.approach.opener}</span>
            <button
              type="button"
              aria-label="Copy the opener"
              className="rounded p-0.5 text-fg-muted hover:text-fg"
              onClick={() => void navigator.clipboard.writeText(brief.approach.opener).then(() => toast.success("Opener copied"))}
            >
              <Copy className="size-3.5" />
            </button>
          </dd>
        </>
      ) : null}
      {first ? (
        <>
          <dt className="text-xs font-medium text-fg-muted">Reach first</dt>
          <dd className="text-fg">
            {person ? (
              <SourceLink source={person} className="font-medium text-accent hover:underline">
                {person.title}
              </SourceLink>
            ) : (
              <span className="font-medium">{first.role}</span>
            )}
            <span className="text-fg-muted"> · {first.why}</span>
          </dd>
        </>
      ) : null}
      {risk ? (
        <>
          <dt className="text-xs font-medium text-warning">Watch out</dt>
          <dd className="text-fg">
            {risk.text}
            <Cites cites={risk.cites} sources={sources} />
          </dd>
        </>
      ) : null}
    </dl>
  );
}
