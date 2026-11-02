import { cn } from "@/shared/lib/cn";
import { Tag } from "@/shared/ui";

export interface SendingFromValue {
  kind: "own" | "outreach";
  email: string | null;
  note?: string | null;
}

/** Top right of every email box: the address it really goes from, and whether that's the rep's own email or an outreach inbox. */
export function SendingFrom({ from, className }: { from: SendingFromValue; className?: string }) {
  return (
    <div data-tour="sending-from" className={cn("flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs sm:justify-end", className)}>
      <span className="text-fg-muted">Sending from</span>
      {from.email ? <span className="font-medium break-all text-fg">{from.email}</span> : <span className="font-medium text-warning">no address yet</span>}
      <Tag color={from.kind === "own" ? "green" : "amber"}>{from.kind === "own" ? "Own email" : "Outreach inbox"}</Tag>
      {from.note ? <span className="w-full text-fg-muted sm:text-right">{from.note}</span> : null}
    </div>
  );
}
