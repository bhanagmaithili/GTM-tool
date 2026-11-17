import { CalendarClock } from "lucide-react";

import { acceptedLine, nextRunLine } from "./backlog";
import type { BacklogChannel } from "./backlogApi";

/** The channel's name, owner and cadence, the Next run banner, and (for a reader who is not the owner) a plain line saying it is read-only. */
export function ChannelHeader({ channel, actions }: { channel: BacklogChannel; actions?: React.ReactNode }) {
  const owner = channel.owner ? channel.owner.name : (channel.owner_note ?? "No owner named yet");
  return (
    <header className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold break-words">{channel.name}</h2>
          <p className="text-sm text-fg-muted">
            {channel.motion_name} · Owner: {owner}
            {channel.cadence ? ` · ${channel.cadence}` : ""} · {acceptedLine(channel.counters)}
          </p>
          {channel.can_manage ? null : <p className="text-sm text-fg-muted">You can read this backlog; its owner decides.</p>}
        </div>
        {actions}
      </div>
      <p role="note" className="flex items-start gap-2 rounded-md border border-line-subtle bg-surface-raised px-3 py-2 text-sm">
        <CalendarClock className="mt-0.5 size-4 shrink-0" aria-hidden />
        <span><span className="font-medium">Next run:</span> {nextRunLine(channel)}</span>
      </p>
    </header>
  );
}
