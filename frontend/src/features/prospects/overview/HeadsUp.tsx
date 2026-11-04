import { CircleAlert, OctagonX } from "lucide-react";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { flagsOf, type FlagKey } from "../flags";
import { RestoreProspect } from "../RestoreProspect";

function words(key: FlagKey, p: ProspectDetail): string {
  switch (key) {
    case "dnc":
      return p.do_not_contact_reason ?? "Don't call or email them.";
    case "may_have_left":
      return `Prospecting found their email at another company${p.email_other_company ? ` (${p.email_other_company})` : ""}, so campaigns won't email them. Check before you reach out.`;
    case "waiting_review":
      return p.buying_role === "adjacent" ? "Adjacent role, so a person approves them. No campaign drafts until then." : "No campaign drafts until someone approves them.";
    case "rejected":
      return "Someone turned them down, so they get no campaign drafts.";
    case "cooldown":
      return `Emailed recently: no new campaign before ${p.cooldown_until ? formatDate(p.cooldown_until) : "the date passes"}.`;
    case "check_mapping":
      return "Their email's domain isn't one of the account's.";
  }
}

/** What to know before reaching out: one plain line per flag, worst first. */
export function HeadsUp({ prospect: p, now, reviewer }: { prospect: ProspectDetail; now: Date; reviewer: boolean }) {
  const flags = flagsOf(p, now, { reviewer });
  if (!flags.length) return null;
  return (
    <ul aria-label="Heads up" data-tour="prospect-headsup" className="flex flex-col gap-1 text-sm">
      {flags.map((key) => (
        <li key={key} className={key === "dnc" ? "flex items-start gap-2 text-danger" : "flex items-start gap-2 text-warning"}>
          {key === "dnc" ? <OctagonX aria-hidden className="mt-0.5 size-4 shrink-0" /> : <CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />}
          <span>
            {key === "dnc" ? <span className="font-medium">Do not contact. </span> : null}
            {words(key, p)}
          </span>
          {key === "rejected" ? <RestoreProspect prospectId={p.id} name={p.name} /> : null}
        </li>
      ))}
    </ul>
  );
}
