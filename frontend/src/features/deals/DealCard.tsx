import { CalendarClock, Clock, GripVertical } from "lucide-react";
import type { DragEvent, MouseEvent } from "react";
import { Link } from "react-router-dom";

import type { DealCard as Deal, DealOptions, EngagementSignal } from "@/shared/api/generated/model";
import { isPlainClick } from "@/shared/lib/clicks";
import { cn } from "@/shared/lib/cn";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { money } from "@/shared/lib/money";
import { colorOf } from "@/shared/lib/picklists";
import { Avatar, Tag, Tooltip } from "@/shared/ui";
import { engagementTone, isPast, shortDate, showsCloseDate } from "./dealSignals";

function Engagement({ side, signal, now }: { side: "Rep" | "Client"; signal: EngagementSignal | null; now: Date }) {
  const tone = engagementTone(signal, now);
  const tip = signal ? (
    <span className="flex max-w-72 flex-col gap-0.5">
      <span className="font-medium">
        {side}: {signal.label}
      </span>
      {signal.detail ? <span className="text-ink-fg/80">{signal.detail}</span> : null}
      {signal.reason ? <span>{signal.reason}</span> : null}
      <span className="text-ink-fg/70">
        {formatDateTime(signal.at)}
        {signal.source_label ? ` · ${signal.source_label}` : ""}
      </span>
    </span>
  ) : (
    `No ${side === "Rep" ? "seller" : "buyer"} touch captured yet`
  );
  return (
    <Tooltip content={tip}>
      <span>
        <Tag color={tone.color} dot>
          {side} · {tone.label}
        </Tag>
      </span>
    </Tooltip>
  );
}

interface Props {
  deal: Deal;
  options: DealOptions | undefined;
  now: Date;
  selected: boolean;
  /** Open in the side panel right now. */
  active?: boolean;
  onSelect: (selected: boolean) => void;
  onOpen: () => void;
  onDragStart?: (event: DragEvent<HTMLElement>) => void;
}

/** What an AE scans for: value, how long it's sat, what's next, and who touched it last. */
export function DealCard({ deal, options, now, selected, active = false, onSelect, onOpen, onDragStart }: Props) {
  const closeVisible = deal.close_date && showsCloseDate(options?.stage_rules, deal.stage);
  // A closed deal's close date is history, not a warning.
  const open = options?.stages.find((stage) => stage.id === deal.stage)?.group !== "closed";
  const openCard = (event: MouseEvent<HTMLElement>) => {
    if (!(event.target as HTMLElement).closest("a, button, input, label")) onOpen();
  };
  return (
    <article
      draggable={Boolean(onDragStart)}
      onDragStart={onDragStart}
      onClick={openCard}
      aria-label={deal.name}
      aria-current={active || undefined}
      data-deal-id={deal.id}
      className={cn(
        "group/card relative flex cursor-pointer flex-col gap-1.5 rounded-lg border p-2.5 text-sm shadow-card",
        "transition-[border-color,box-shadow,background-color] duration-(--ui-duration-base) ease-enter hover:border-fg-subtle/60 hover:shadow-raised",
        active ? "bg-accent-soft" : "bg-surface",
        selected || active ? "border-accent ring-1 ring-accent" : "border-line",
      )}
    >
      <div className="flex items-start gap-1.5">
        <input
          type="checkbox"
          aria-label={`Select ${deal.name}`}
          checked={selected}
          onChange={(event) => onSelect(event.target.checked)}
          className={cn("mt-0.5 size-3.5 shrink-0 accent-accent transition-opacity duration-(--ui-duration-fast)", selected ? "" : "opacity-0 group-hover/card:opacity-100 focus:opacity-100")}
        />
        <div className="min-w-0 flex-1">
          <Link
            to={`/deals/${deal.id}`}
            onClick={(event) => {
              if (!isPlainClick(event)) return;
              event.preventDefault();
              onOpen();
            }}
            className="line-clamp-2 font-medium text-fg hover:underline"
          >
            {deal.name}
          </Link>
          <div className="truncate text-xs text-fg-muted">{deal.account?.name ?? "No account"}</div>
        </div>
        {deal.priority ? <Tag color={colorOf(options?.priorities, deal.priority)}>{deal.priority}</Tag> : null}
        {onDragStart ? <GripVertical aria-hidden className="size-3.5 shrink-0 cursor-grab text-fg-subtle opacity-0 transition-opacity duration-(--ui-duration-fast) group-hover/card:opacity-100" /> : null}
      </div>

      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <span className="font-semibold text-fg tabular-nums">{money(deal.value, deal.currency)}</span>
        <Tooltip content={deal.stall_threshold_days ? `${deal.days_in_stage} days in this stage; stalls after ${deal.stall_threshold_days} business days` : `${deal.days_in_stage} days in this stage`}>
          <span className={cn("inline-flex items-center gap-0.5 tabular-nums", deal.stalled ? "font-medium text-warning" : "text-fg-muted")}>
            <Clock aria-hidden className="size-3" /> {deal.days_in_stage}d
          </span>
        </Tooltip>
        {closeVisible && deal.close_date ? (
          <Tooltip content="Close date">
            <span className={cn("inline-flex items-center gap-0.5", open && isPast(deal.close_date, now) ? "font-medium text-danger" : "text-fg-muted")}>
              <CalendarClock aria-hidden className="size-3" /> {shortDate(deal.close_date, now)}
            </span>
          </Tooltip>
        ) : null}
        {deal.commit ? <Tag color="green">Commit</Tag> : null}
      </div>

      {deal.next_step ? (
        <p className="line-clamp-2 text-xs text-fg-muted">
          <span className="text-fg">Next:</span> {deal.next_step}
          {deal.next_step_updated_at ? <span className="text-fg-subtle"> · {formatRelative(deal.next_step_updated_at, now)}</span> : null}
        </p>
      ) : (
        <p className="text-xs text-fg-subtle">No next step</p>
      )}

      <div className="flex items-center gap-1">
        <div className="flex min-w-0 flex-1 flex-wrap gap-1">
          <Engagement side="Rep" signal={deal.seller} now={now} />
          <Engagement side="Client" signal={deal.client} now={now} />
          {deal.tags.slice(0, 2).map((tag) => (
            <Tag key={tag}>{tag}</Tag>
          ))}
        </div>
        <Tooltip content={deal.owner ? `AE: ${deal.owner.name}` : "No AE"}>
          <span>
            <Avatar name={deal.owner?.name ?? null} size="sm" />
          </span>
        </Tooltip>
      </div>
    </article>
  );
}
