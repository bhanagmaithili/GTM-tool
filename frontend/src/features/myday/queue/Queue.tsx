import { X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { snoozeTo } from "@/features/tasks/taskDue";
import { usePreference } from "@/shared/session/preferences";
import { Button, Segmented } from "@/shared/ui";
import { anchors } from "./anchors";
import { dialOf } from "./buildQueue";
import { verbCounts } from "./count";
import { FILTER_LABEL, matches, type DayFilter } from "./dayFilter";
import { groupQueue, isCallGroup, tasksOf, type QueueEntry } from "./group";
import { partsFor } from "./kinds";
import type { RowContext } from "./kinds/shared";
import { QueueGroupRow } from "./QueueGroupRow";
import { QueueRow } from "./QueueRow";
import type { QueueItem, QueueVerb } from "./types";
import { useLeavingRows } from "./useLeavingRows";
import { useQueueKeys } from "./useQueueKeys";

export const SHOWN = 10;

export type Tab = "all" | QueueVerb;
const TABS: { value: Tab; label: string }[] = [
  { value: "all", label: "All" },
  { value: "approve", label: "Approve" },
  { value: "decide", label: "Decide" },
  { value: "do", label: "Do" },
];

interface Props {
  items: QueueItem[];
  ctx: RowContext;
  tasksHref: string;
  /** The Now card holds the page's ink until someone moves through the list. */
  nowHoldsInk: boolean;
  /** The row in the Now card while it holds that ink: the keys act on it until someone moves through the list. */
  upNext?: QueueEntry | null;
  /** The section bar asks for a tab: show it, with nothing filtered, and bring the queue into view. */
  pick?: { tab: Tab; at: number } | null;
  /** The header's counts: filter the queue to exactly what was clicked, and bring it into view. */
  asked?: { filter: DayFilter; at: number } | null;
  /** Everything, the row in the Now card too, so a filter shows every item its count counts. */
  everything?: QueueItem[];
  onHelp: () => void;
  onMoved: () => void;
  moved: boolean;
}

/** One ranked list of what needs this person: approve, decide or do. */
export function Queue({ items, ctx, tasksHref, nowHoldsInk, upNext, asked, pick, everything, onHelp, onMoved, moved }: Props) {
  const [stored, setStored] = usePreference<Tab>("myday.queue_tab", "all");
  const [all, setAll] = useState(false);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [filter, setFilter] = useState<DayFilter | null>(null);
  const section = useRef<HTMLElement>(null);
  const filtered = useMemo(() => (filter ? groupQueue((everything ?? items).filter((item) => matches(filter, item, ctx.now))) : null), [filter, everything, items, ctx.now]);
  const entries = useMemo(() => groupQueue(items), [items]);
  // Things, not rows: "6 close dates to fix" is one row and six things, and the numbers say six.
  const counts = useMemo(() => verbCounts(entries), [entries]);
  const shownTabs = TABS.filter((tab) => tab.value === "all" || counts[tab.value] > 0);
  const tab: Tab = counts[stored] ? stored : "all";
  const visible = filtered ?? (tab === "all" ? entries : entries.filter((entry) => entry.verb === tab));
  const shown = all ? visible : visible.slice(0, SHOWN);
  const more = visible.length - shown.length;
  const rows = useLeavingRows(shown, entries);
  const firstId = shown[0]?.id ?? null;
  const focus = focusId && shown.some((entry) => entry.id === focusId) ? focusId : firstId;
  const showFocus = moved || !nowHoldsInk;
  // A key acts only on what looks selected: the highlighted row, or else Up next.
  const selected = showFocus ? focus : (upNext?.id ?? null);

  useEffect(() => {
    if (!asked) return;
    setFilter(asked.filter);
    setAll(true);
    section.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    // Only when the header asks again.
  }, [asked?.at]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!pick) return;
    setFilter(null);
    setStored(pick.tab);
    // Only when the section bar asks again.
  }, [pick?.at]); // eslint-disable-line react-hooks/exhaustive-deps
  const pickTab = (next: Tab) => {
    setFilter(null);
    setStored(next);
  };

  const entryOf = (id: string) => (id === upNext?.id ? upNext : entries.find((one) => one.id === id));
  const itemOf = (id: string) => {
    const entry = entryOf(id);
    return entry?.type === "item" ? entry.item : null;
  };
  useQueueKeys(
    {
      ids: shown.map((entry) => entry.id),
      focusId: selected,
      onFocus: (id) => {
        setFocusId(id);
        onMoved();
        document.querySelector(`[data-queue-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
      },
      onTab: (index) => {
        const next = shownTabs[index];
        if (next) pickTab(next.value);
      },
      onHelp,
      onCall: (id) => {
        const item = itemOf(id);
        const dial = item ? dialOf(item) : null;
        if (dial) ctx.call(dial);
      },
      onEmail: (id) => {
        const item = itemOf(id);
        if (item?.callable?.email) ctx.touch("email", item.callable);
      },
      onDone: (id) => {
        const item = itemOf(id);
        if (item?.kind === "task" && item.source.can_manage) void ctx.actions.complete(item.source.id);
        if (item?.kind === "commitment" && item.source.can_manage) void ctx.actions.complete(item.source.id);
        if (item?.kind === "callback") ctx.moveFollowUp(item.source, null);
      },
      onSnooze: (id) => {
        const item = itemOf(id);
        const until = snoozeTo("tomorrow", ctx.now, ctx.morningHour);
        const group = entryOf(id);
        if (group?.type === "group" && isCallGroup(group)) {
          const manageable = tasksOf(group.items).filter((task) => task.can_manage);
          if (manageable.length) ctx.snoozeAll(manageable, until);
        }
        if ((item?.kind === "task" || item?.kind === "commitment" || item?.kind === "step") && item.source.can_manage) void ctx.actions.reschedule(item.source.id, until, item.source.due_at);
        if (item?.kind === "callback") ctx.moveFollowUp(item.source, until);
        if (item?.kind === "inbox") ctx.inbox.snooze.mutate({ id: item.source.id, until });
      },
    },
    ctx.canAct,
  );

  const seen = new Set<string>();
  const intentIndex = { at: 0 };
  const label = ctx.canAct ? "Your queue" : "Their queue";
  return (
    <section ref={section} id="myday-queue" aria-label={label} data-tour="myday-queue" className="flex min-w-0 scroll-mt-14 flex-col gap-3">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h2 className="shrink-0 text-xs font-medium tracking-wide whitespace-nowrap text-fg-subtle uppercase">{label}</h2>
        {filter ? (
          <Button variant="secondary" size="sm" onClick={() => setFilter(null)} aria-label={`Showing only ${FILTER_LABEL[filter]}. Show everything`}>
            Only {FILTER_LABEL[filter]} <X aria-hidden />
          </Button>
        ) : entries.length ? (
          <div className="max-w-full min-w-0 overflow-x-auto [scrollbar-width:none]" data-tour="myday-queue-tabs">
            <Segmented label="Show" options={shownTabs.map((one) => ({ value: one.value, label: `${one.label} ${counts[one.value]}` }))} value={tab} onChange={pickTab} />
          </div>
        ) : null}
      </div>
      {shown.length ? (
        <ul aria-label={label} className="min-w-0 divide-y divide-line-subtle overflow-hidden rounded-lg border border-line">
          {rows.map((entry) => {
            const focused = showFocus && entry.id === focus;
            const tours = anchors(entry, seen, intentIndex);
            return entry.type === "group" ? (
              <QueueGroupRow key={entry.id} group={entry} ctx={ctx} focused={focused} ink={focused} leaving={entry.leaving} onFocus={() => setFocusId(entry.id)} {...tours} />
            ) : (
              <QueueRow key={entry.id} id={entry.id} parts={partsFor(entry.item, ctx)} canAct={ctx.canAct} focused={focused} ink={focused} leaving={entry.leaving} onFocus={() => setFocusId(entry.id)} {...tours} />
            );
          })}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">
          {filter ? `Nothing ${FILTER_LABEL[filter]} here. ` : "Nothing's waiting on you. "}
          <Link to={tasksHref} className="text-accent hover:underline">
            All tasks
          </Link>
        </p>
      )}
      {more > 0 ? (
        <Button variant="ghost" size="sm" className="self-start" onClick={() => setAll(true)}>
          Show {more} more
        </Button>
      ) : null}
    </section>
  );
}
