import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import type { ProspectDetail } from "@/shared/api/generated/model";
import { formatDate, formatRelative } from "@/shared/lib/format";
import { roleOf } from "../agentFields";

/** Why prospecting picked them. Quiet when it hasn't said, and the role tag stays in the header. */
export function WhyThisPerson({ prospect: p }: { prospect: ProspectDetail }) {
  const [open, setOpen] = useState(false);
  const why = p.why_this_person?.trim();
  const facts = [p.persona_match === "core" ? "Core role" : p.persona_match === "adjacent" ? "Adjacent role" : null, p.rank && p.account ? `ranked ${p.rank} at ${p.account.name}` : null, p.role_verified_at ? `role checked ${formatRelative(p.role_verified_at)}` : null].filter(Boolean).join(" · ");
  const quiet = p.prospected_at ? `Prospecting checked their details on ${formatDate(p.prospected_at)}.` : roleOf(p.buying_role) && p.title?.trim() ? "Role from their title." : null;
  if (!why && !quiet) return null;
  return (
    <section data-tour="prospect-why" className="flex flex-col gap-1">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Why this person</h2>
        {facts ? <span className="text-xs text-fg-subtle">{facts}</span> : null}
      </div>
      {why ? (
        <div className="flex items-start gap-1.5 text-sm text-fg">
          <ZippyMark className="mt-0.5 size-3.5 shrink-0" />
          <p className="min-w-0">
            <button type="button" onClick={() => setOpen(!open)} className={open ? "whitespace-pre-line text-left" : "line-clamp-2 text-left"}>
              {why}
            </button>
            {p.evidence_url ? (
              <a href={p.evidence_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
                Evidence <ExternalLink aria-hidden className="size-3" />
              </a>
            ) : null}
          </p>
        </div>
      ) : (
        <p className="text-sm text-fg-subtle">{quiet}</p>
      )}
    </section>
  );
}
