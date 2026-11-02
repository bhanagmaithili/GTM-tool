import { Linkedin, Mail, Phone } from "lucide-react";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Tag, Tooltip } from "@/shared/ui";
import { emailState } from "./agentFields";
import { gmailCompose, safeLinkedIn } from "./links";

function localClock(timezone: string | null, now: Date): { time: string; working: boolean } | null {
  if (!timezone) return null;
  try {
    const hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: timezone, hour: "numeric", hourCycle: "h23" }).format(now));
    return { time: new Intl.DateTimeFormat("en-US", { timeZone: timezone, hour: "numeric", minute: "2-digit" }).format(now).toLowerCase(), working: hour >= 8 && hour < 18 };
  } catch {
    return null;
  }
}

const ICON = "grid size-6 shrink-0 place-items-center rounded hover:bg-surface-overlay";

/** Can I reach them, and how: one cell in place of the phone, email and local-time columns. */
export function ReachCell({ p, now, onCall, tour }: { p: ProspectListItem; now: Date; onCall?: (p: ProspectListItem) => void; tour?: string }) {
  if (p.do_not_contact) return <span className="text-sm whitespace-nowrap text-danger">Do not contact</span>;
  const email = emailState(p);
  const linkedin = safeLinkedIn(p.linkedin_url);
  const clock = localClock(p.timezone, now);
  return (
    <span data-tour={tour} className="flex items-center gap-0.5" onClick={(event) => event.stopPropagation()}>
      {p.email ? (
        <Tooltip content={`${p.email}: ${email.hint}`}>
          <a href={gmailCompose(p.email)} target="_blank" rel="noreferrer" aria-label={`Email: ${email.label}`} className={cn(ICON, "relative", email.sendable ? "text-fg" : "text-fg-subtle")}>
            <Mail aria-hidden className="size-3.5" />
            {email.sendable ? null : <span aria-hidden className="absolute h-px w-4 rotate-45 bg-danger" />}
          </a>
        </Tooltip>
      ) : (
        <span className="size-6 shrink-0" />
      )}
      {p.phone ? (
        <Tooltip content={[p.phone, p.phone_type, clock ? `${clock.time} their time` : null].filter(Boolean).join(" · ")}>
          <button type="button" disabled={!onCall} onClick={() => onCall?.(p)} aria-label={`Phone: ${p.phone_type ?? "number"}${clock ? `, ${clock.time} their time` : ""}`} className={cn(ICON, "text-fg")}>
            <Phone aria-hidden className="size-3.5" />
          </button>
        </Tooltip>
      ) : (
        <span className="size-6 shrink-0" />
      )}
      {linkedin ? (
        <a href={linkedin} target="_blank" rel="noreferrer" aria-label="LinkedIn profile" className={cn(ICON, "text-fg-muted")}>
          <Linkedin aria-hidden className="size-3.5" />
        </a>
      ) : (
        <span className="size-6 shrink-0" />
      )}
      {clock && p.phone ? <span className={cn("ml-1 text-xs whitespace-nowrap tabular-nums", clock.working ? "text-fg-muted" : "text-fg-subtle")}>{clock.time}</span> : null}
      {p.phone_status === "invalid" ? <Tag color="red">Invalid</Tag> : null}
    </span>
  );
}
