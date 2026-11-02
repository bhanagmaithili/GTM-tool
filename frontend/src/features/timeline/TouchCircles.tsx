import { CalendarCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { KIND_ICON } from "@/features/sequences/stepCopy";
import type { PersonTouches, TouchOut } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { Tooltip } from "@/shared/ui";

// As many as sit on one line in a table. The rest are counted at the left of the row.
const SHOWN = 12;

const STATE: Record<TouchOut["state"], { label: string; className: string }> = {
  planned: { label: "Not sent yet", className: "border border-dashed border-line text-fg-subtle" },
  sent: { label: "No response yet", className: "bg-tag-amber-bg text-tag-amber-fg" },
  positive: { label: "Positive", className: "bg-tag-green-bg text-tag-green-fg" },
  negative: { label: "Negative", className: "bg-tag-red-bg text-tag-red-fg" },
  meeting: { label: "Meeting booked", className: "bg-tag-blue-bg text-tag-blue-fg" },
};
const CHANNEL: Record<TouchOut["channel"], string> = { email: "Email", linkedin: "LinkedIn", call: "Call", meeting: "Meeting" };

function TouchDetails({ touch }: { touch: TouchOut }) {
  const when = touch.at ? (touch.state === "planned" ? `Due ${formatDateTime(touch.at)}` : formatDateTime(touch.at)) : touch.state === "planned" ? "Not scheduled yet" : "Date not known";
  return (
    <span className="flex flex-col gap-0.5 text-left">
      <span className="font-medium">
        {touch.number}. {touch.step_name ?? CHANNEL[touch.channel]}
      </span>
      <span>{[when, touch.by].filter(Boolean).join(" · ")}</span>
      {touch.first_line ? <span className="line-clamp-2">{touch.first_line}</span> : null}
      <span>{touch.reply_label ?? STATE[touch.state].label}</span>
      {touch.reply_summary ? <span className="line-clamp-3">{touch.reply_summary}</span> : null}
    </span>
  );
}

export function TouchCircle({ touch, prospectId, back }: { touch: TouchOut; prospectId: string; back?: object }) {
  const Icon = touch.channel === "meeting" ? CalendarCheck : KIND_ICON[touch.channel];
  const state = STATE[touch.state];
  const label = [`Touch ${touch.number}`, CHANNEL[touch.channel], touch.reply_label ?? state.label, touch.at ? formatDate(touch.at) : null].filter(Boolean).join(", ");
  return (
    <Tooltip content={<TouchDetails touch={touch} />}>
      <Link
        to={`/prospects/${prospectId}?tab=${touch.state === "planned" ? "outreach" : "activity"}`}
        state={back}
        aria-label={label}
        onClick={(event) => event.stopPropagation()}
        className={cn("grid size-5 shrink-0 place-items-center rounded-full transition-opacity hover:opacity-75 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none [&_svg]:size-3", state.className)}
      >
        {Icon ? <Icon aria-hidden /> : null}
      </Link>
    </Tooltip>
  );
}

/** One person's touches, oldest on the left. */
export function TouchRow({ row, back }: { row: PersonTouches | undefined; back?: object }) {
  if (!row?.touches.length) return <span className="text-xs text-fg-subtle">Not contacted</span>;
  const hidden = Math.max(0, row.touches.length - SHOWN);
  const earlier = row.earlier + hidden;
  return (
    <span className="flex min-w-0 flex-col gap-1">
      <span className="flex items-center gap-1">
        {earlier ? (
          <Tooltip content={`${earlier} earlier ${earlier === 1 ? "touch" : "touches"}`}>
            <span className="text-2xs text-fg-subtle tabular-nums">+{earlier}</span>
          </Tooltip>
        ) : null}
        {row.touches.slice(hidden).map((touch) => (
          <TouchCircle key={touch.number} touch={touch} prospectId={row.prospect_id} back={back} />
        ))}
      </span>
      <CampaignLine current={row.current} />
    </span>
  );
}

function CampaignLine({ current }: { current: PersonTouches["current"] }) {
  if (!current) return null;
  const next = current.next_label ? `next: ${current.next_label}${current.next_at ? `, ${formatDate(current.next_at)}` : ""}` : null;
  const line = [current.label, next].filter(Boolean).join(" · ");
  // A step's name can run long, and in a table a long line would push the columns after it off the screen.
  return (
    <span title={line} className="max-w-80 truncate text-xs text-fg-muted">
      {line}
    </span>
  );
}

const KEY: TouchOut["state"][] = ["planned", "sent", "positive", "negative", "meeting"];

/** What the colours mean. */
export function TouchKey() {
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
      {KEY.map((state) => (
        <span key={state} className="inline-flex items-center gap-1">
          <span aria-hidden className={cn("size-2.5 rounded-full", STATE[state].className)} />
          {STATE[state].label}
        </span>
      ))}
    </span>
  );
}
