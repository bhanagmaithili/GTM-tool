import { CalendarClock, ChevronRight, CircleCheck, ClipboardCheck, Layers, Phone, UserPlus } from "lucide-react";
import { useState, type ReactNode } from "react";

import { ZippyMark } from "@/features/zippy/ZippyMark";
import type { AlertView, CloseDate } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Button, MenuItem } from "@/shared/ui";
import { dialOf } from "./buildQueue";
import { isCallGroup, tasksOf, type QueueEntry } from "./group";
import { partsFor } from "./kinds";
import { snoozeChoices, type Ink, type RowContext, type RowParts } from "./kinds/shared";
import { QueueRow } from "./QueueRow";
import type { DealRow, QueueItem } from "./types";

type Group = Extract<QueueEntry, { type: "group" }>;

const alertsOf = (items: QueueItem[]): AlertView[] => items.flatMap((item) => (item.kind === "intent" ? [item.source] : []));
const dealsOf = (items: QueueItem[]): DealRow[] => items.flatMap((item) => (item.kind === "cooling" || item.kind === "deal_move" ? [item.source] : []));
const closeDatesOf = (items: QueueItem[]): CloseDate[] => items.flatMap((item) => (item.kind === "close_date" ? [item.source] : []));

/** The people behind a group, so a group of names doesn't hide who's in it. */
function names(items: QueueItem[]): string {
  const of = (item: QueueItem): string | null => {
    if (item.kind === "task" || item.kind === "step") return item.source.prospect?.name ?? item.source.record?.name ?? null;
    if (item.kind === "new_lead") return item.source.account.name;
    if (item.kind === "cooling" || item.kind === "deal_move") return item.source.name;
    if (item.kind === "close_date") return item.source.name;
    if (item.kind === "meddpicc") return item.source.deal_name;
    if (item.kind === "intent") return item.source.deal_name ?? null;
    return null;
  };
  const known = items.map(of).filter(Boolean);
  const shown = known.slice(0, 3).join(" · ");
  return known.length > 3 ? `${shown} · +${known.length - 3}` : shown;
}

function groupMark(key: string): ReactNode {
  if (key === "intent:signal") return <ZippyMark className="size-4" />;
  if (key === "close_dates") return <CalendarClock />;
  if (key === "meddpicc") return <ClipboardCheck />;
  if (key === "cooling" || key === "next_step_overdue") return <Layers />;
  if (key.startsWith("lead:")) return <UserPlus />;
  if (key === "warm_followups") return <Phone />;
  return <CircleCheck />;
}

function primaryOf(group: Group, ctx: RowContext, expand: () => void): RowParts["primary"] {
  const { key, items } = group;
  const button = (label: string, onClick: () => void) => (ink: Ink) => (
    <Button size="sm" variant={ink} onClick={onClick}>
      {label}
    </Button>
  );
  if (key === "close_dates") return button("Open list", () => ctx.openCloseDates(closeDatesOf(items)));
  if (key === "cooling") return button("Open list", () => ctx.openDeals(dealsOf(items), group.title));
  if (key === "next_step_overdue") return button("Open list", () => ctx.openDeals(dealsOf(items), group.title));
  if (key === "intent:signal") return button("Review", () => ctx.openIntent(alertsOf(items)));
  if (key.startsWith("seq:")) return button("Work through", () => ctx.openSteps(tasksOf(items)));
  const dials = items.flatMap((item) => {
    const prospect = item.kind === "task" ? item.source.prospect : null;
    if (prospect?.phone) return [{ prospectId: prospect.id, name: prospect.name, phone: prospect.phone }];
    const dial = dialOf(item);
    return dial ? [dial] : [];
  });
  // Nobody with a number to dial: open the list, and each person's row offers email or LinkedIn.
  return button(dials.length ? `Call ${dials.length}` : "Work through", () => (dials.length ? ctx.callAll(dials) : expand()));
}

interface Props {
  group: Group;
  ctx: RowContext;
  focused: boolean;
  ink: boolean;
  onFocus?: () => void;
  tour?: string;
  tourInner?: string;
  leaving?: boolean;
}

/** Four or more of the same thing, as one row. The chevron shows every one of them with its own actions. */
export function QueueGroupRow({ group, ctx, focused, ink, onFocus, tour, tourInner, leaving }: Props) {
  const [open, setOpen] = useState(false);
  const { key, items, id } = group;
  const first = items[0];
  // Grouping knows only the stored channel; the page knows what the workspace calls it.
  const title = first.kind === "new_lead" ? `${items.length} new leads · ${ctx.channelLabel(first.source.channel) || "No channel"}` : group.title;
  const tasks = tasksOf(items);
  const manageable = tasks.filter((task) => task.can_manage);
  const parts: RowParts = {
    kind: items[0].kind,
    mark: groupMark(key),
    title,
    subtitle: names(items),
    primary: primaryOf(group, ctx, () => setOpen(true)),
    // On a day you can only read, nothing can be managed, and the button still shows, greyed like the rest.
    snooze: isCallGroup(group) && (manageable.length || !ctx.canAct) ? snoozeChoices(ctx, (until) => ctx.snoozeAll(manageable, until), "Snooze all until") : undefined,
    menu:
      key === "close_dates" ? (
        <MenuItem onSelect={ctx.skipCloseDatesThisWeek}>Not this week</MenuItem>
      ) : key === "warm_followups" && manageable.length ? (
        <MenuItem onSelect={() => ctx.allDone(manageable)}>Mark all done</MenuItem>
      ) : undefined,
    label: title,
  };
  const chevron = (
    <button
      type="button"
      aria-expanded={open}
      aria-label={open ? `Hide ${title}` : `Show ${title}`}
      onClick={() => setOpen((current) => !current)}
      className="-ml-1 grid size-5 shrink-0 place-items-center rounded text-fg-muted hover:text-fg"
    >
      <ChevronRight aria-hidden className={cn("size-4 transition-transform", open && "rotate-90")} />
    </button>
  );
  return (
    <>
      <QueueRow parts={parts} id={id} canAct={ctx.canAct} focused={focused} ink={ink} onFocus={onFocus} tour={tour} tourInner={tourInner} lead={chevron} leaving={leaving} />
      {open
        ? items.map((item) => (
            <QueueRow key={item.id} parts={partsFor(item, ctx)} id={item.id} canAct={ctx.canAct} focused={false} ink={false} lead={<span aria-hidden className="w-5 shrink-0" />} />
          ))
        : null}
    </>
  );
}
