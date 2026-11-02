import { CalendarCheck, Link2, Video } from "lucide-react";

import { IgnoreMeetingItems } from "@/features/meetings/IgnoreMeeting";
import { dayLabel, timeOf } from "@/features/meetings/meetingTime";
import { OutcomeQuick } from "@/features/meetings/OutcomeQuick";
import { ZippyMark } from "@/features/zippy/ZippyMark";
import { formatRelative } from "@/shared/lib/format";
import { Button, MenuItem, MenuSeparator } from "@/shared/ui";
import { FROM_MY_DAY } from "./rowText";
import { MenuLink, PrimaryLink, type RowContext, type RowParts } from "./shared";
import type { ItemOf } from "../types";

type MeetingItem = ItemOf<"missing_notes" | "log_outcome" | "link_account">;

export function meetingParts(item: MeetingItem, ctx: RowContext): RowParts {
  if (item.kind === "missing_notes") {
    const row = item.source;
    const title = row.title ?? row.deal_name;
    return {
      kind: "missing_notes",
      mark: <ZippyMark className="size-4" />,
      title: `No notes from ${title}`,
      href: `/meetings/${row.meeting_id}`,
      subtitle: "Paste the transcript, say it in a voice note, or mark a no-show",
      agent: "Deal Assistant",
      due: { label: formatRelative(row.scheduled_at, ctx.now) },
      primary: (ink) => (
        <Button size="sm" variant={ink} data-tour="myday-add-notes" onClick={() => ctx.openNotes({ id: row.meeting_id, title })}>
          Add notes
        </Button>
      ),
      menu: (
        <>
          <MenuLink to={`/meetings/${row.meeting_id}`} state={FROM_MY_DAY}>
            Open meeting
          </MenuLink>
          <MenuSeparator />
          <IgnoreMeetingItems meetingId={row.meeting_id} named />
        </>
      ),
      label: `No notes from ${title}`,
    };
  }
  const m = item.source;
  const when = `${dayLabel(m.at, ctx.now)}, ${timeOf(m.at)}`;
  if (item.kind === "log_outcome") {
    return {
      kind: "log_outcome",
      mark: <CalendarCheck />,
      title: `How did ${m.title} go?`,
      href: `/meetings/${m.id}?tab=outcome`,
      subtitle: [when, m.account?.name].filter(Boolean).join(" · "),
      primary: (ink) => <OutcomeQuick meetingId={m.id} status="scheduled" outcomes={ctx.outcomes} actions={ctx.meetingActions} variant={ink} />,
      menu: (
        <>
          <MenuItem onSelect={() => ctx.openNotes({ id: m.id, title: m.title })}>Add notes</MenuItem>
          <MenuLink to={`/meetings/${m.id}?tab=outcome`} state={FROM_MY_DAY}>
            Open meeting
          </MenuLink>
          <MenuSeparator />
          <IgnoreMeetingItems meetingId={m.id} named />
        </>
      ),
      label: `Say how ${m.title} went`,
    };
  }
  return {
    kind: "link_account",
    mark: <Link2 />,
    title: m.title,
    href: `/meetings/${m.id}`,
    subtitle: `${when} · No account`,
    primary: (ink) => (
      <PrimaryLink to={`/meetings/${m.id}?link=1`} ink={ink} state={FROM_MY_DAY}>
        Link account
      </PrimaryLink>
    ),
    menu: (
      <>
        {m.url && new Date(m.at) >= ctx.now ? (
          <MenuItem asChild>
            <a href={m.url} target="_blank" rel="noreferrer">
              <Video /> Join
            </a>
          </MenuItem>
        ) : null}
        <MenuLink to={`/meetings/${m.id}`} state={FROM_MY_DAY}>
          Open meeting
        </MenuLink>
        <MenuSeparator />
        <IgnoreMeetingItems meetingId={m.id} named />
      </>
    ),
    label: `Link ${m.title} to an account`,
  };
}
