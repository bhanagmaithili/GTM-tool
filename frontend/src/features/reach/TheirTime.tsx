import { Link } from "react-router-dom";

import { useGetTheirTimes } from "@/shared/api/generated/prospects/prospects";
import { cn } from "@/shared/lib/cn";
import { useNow } from "@/shared/lib/useNow";
import { theirClock } from "@/shared/lib/zones";

interface Props {
  timezone: string | null | undefined;
  /** Whose time it is, when there's more than one. */
  name?: string | null;
  /** A queued email: when it goes, in their time and the rep's. */
  goesAt?: string | null;
  /** Where to set it, when it isn't known. */
  prospectId?: string | null;
  className?: string;
}

/** What time it is where they are, before anything's sent (spec 41.2). Information only: it never stops a send. */
export function TheirTime({ timezone, name, goesAt, prospectId, className }: Props) {
  const now = useNow();
  const clock = theirClock(timezone, now);
  const who = name ? `${name}: ` : "";
  if (!clock) {
    return (
      <p data-tour="their-time" className={cn("text-xs text-fg-muted", className)}>
        {who}Time zone unknown.{" "}
        {prospectId ? (
          <Link to={`/prospects/${prospectId}`} className="text-accent hover:underline">
            Set it
          </Link>
        ) : null}
      </p>
    );
  }
  const going = goesAt ? theirClock(timezone, new Date(goesAt), false) : null;
  const yours = goesAt ? new Date(goesAt).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase() : null;
  return (
    <p data-tour="their-time" className={cn("text-xs text-fg-muted", className)}>
      {who}Their time: {clock.time}, {clock.where}
      {clock.afterHours ? <span className="font-medium text-warning"> · after hours there</span> : null}
      {going ? ` · Goes out ${going.time} their time (${yours} yours)` : null}
    </p>
  );
}

/** Each recipient's time, for the people the CRM knows by their address. */
export function TheirTimes({ emails, className }: { emails: string[]; className?: string }) {
  const wanted = emails.map((email) => email.trim().toLowerCase()).filter(Boolean);
  const { data } = useGetTheirTimes({ email: wanted }, { query: { enabled: wanted.length > 0, staleTime: 5 * 60_000 } });
  if (!data?.length) return null;
  return (
    <div className={cn("flex flex-col gap-0.5", className)}>
      {data.map((person) => (
        <TheirTime key={person.email} timezone={person.timezone} name={data.length > 1 ? (person.name ?? person.email) : null} prospectId={person.prospect_id} />
      ))}
    </div>
  );
}
