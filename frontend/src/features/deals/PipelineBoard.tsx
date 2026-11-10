import { Plus } from "lucide-react";
import { useState, type DragEvent } from "react";

import type { DealCard as Deal, DealOptions } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { describeTotals, totalsByCurrency } from "@/shared/lib/money";
import { Button, Skeleton, Stagger, Tag, Tooltip } from "@/shared/ui";
import { DealCard } from "./DealCard";
import { usePageWorkspace } from "@/shared/session/workspace";
import { boardColumns } from "./stageOrder";

const PAGE = 20;

interface Props {
  deals: Deal[] | undefined;
  options: DealOptions | undefined;
  onlyStages: string[];
  now: Date;
  selected: ReadonlySet<string>;
  /** The deal open in the side panel. */
  activeId?: string | null;
  onSelect: (id: string, selected: boolean) => void;
  onOpen: (deal: Deal) => void;
  onMove: (deal: Deal, stage: string) => void;
  onCreate: (stage: string) => void;
}

/** One column per stage, active first; drag a card to move it, totals stay per currency. */
export function PipelineBoard({ deals, options, onlyStages, now, selected, activeId, onSelect, onOpen, onMove, onCreate }: Props) {
  const [shown, setShown] = useState<Record<string, number>>({});
  const [dragging, setDragging] = useState<Deal | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const partner = usePageWorkspace() === "partner";
  const columns = boardColumns(options, deals ?? [], onlyStages, partner);
  const byStage = new Map<string, Deal[]>();
  for (const deal of deals ?? []) byStage.set(deal.stage, [...(byStage.get(deal.stage) ?? []), deal]);

  const drop = (event: DragEvent<HTMLElement>, stage: string) => {
    event.preventDefault();
    setOver(null);
    if (dragging && dragging.stage !== stage && !(partner && columns.some((column) => column.id === stage && column.ghost))) onMove(dragging, stage);
    setDragging(null);
  };

  return (
    <div className="flex min-h-0 flex-1 gap-3 overflow-x-auto px-4 py-3 md:px-6" role="list" aria-label="Pipeline stages">
      {columns.map((column, index) => {
        const items = byStage.get(column.id) ?? [];
        const limit = shown[column.id] ?? PAGE;
        const totals = describeTotals(totalsByCurrency(items));
        const firstClosed = column.closed && index > 0 && !columns[index - 1].closed;
        return (
          <section
            key={column.id}
            role="listitem"
            aria-label={column.label}
            onDragOver={(event) => {
              if (dragging && dragging.stage !== column.id && !(partner && column.ghost)) {
                event.preventDefault();
                setOver(column.id);
              }
            }}
            onDragLeave={() => setOver((current) => (current === column.id ? null : current))}
            onDrop={(event) => drop(event, column.id)}
            className={cn(
              "flex w-72 shrink-0 flex-col rounded-xl border bg-surface-raised transition-colors duration-(--ui-duration-fast)",
              over === column.id ? "border-accent bg-accent-soft" : "border-line-subtle",
              firstClosed && "ml-3",
              column.closed && "opacity-90",
            )}
          >
            <header className="flex items-center gap-2 px-3 pt-2.5 pb-2">
              <Tag color={column.color} dot className={cn("min-w-0", column.closed && "opacity-80")}>
                {column.label}
              </Tag>
              <span className="text-xs text-fg-muted tabular-nums">{formatNumber(items.length)}</span>
              {column.ghost ? (
                <Tooltip content={partner ? "These deals are in a Sales stage, which Partnerships doesn't use. Open each one and move it to a partner stage." : "This stage isn't in the workspace's stage list any more. Move these deals to a current stage."}>
                  <span className="text-xs text-warning">{partner ? "Not a partner stage" : "Unlisted"}</span>
                </Tooltip>
              ) : null}
              <div className="ml-auto flex items-center gap-1">
                <Tooltip content={totals.title}>
                  <span className={cn("text-xs whitespace-nowrap tabular-nums", items.some((deal) => deal.value) ? "text-success" : "text-fg-subtle")}>{totals.text}</span>
                </Tooltip>
                {!column.ghost ? (
                  <Button size="icon-sm" variant="ghost" aria-label={`New deal in ${column.label}`} onClick={() => onCreate(column.id)}>
                    <Plus />
                  </Button>
                ) : null}
              </div>
            </header>
            <Stagger ready={deals !== undefined} className="flex min-h-24 flex-1 flex-col gap-2 overflow-y-auto px-2 pb-2">
              {deals === undefined
                ? Array.from({ length: column.closed ? 1 : 3 }, (_, i) => <Skeleton key={i} className="h-28" />)
                : items.slice(0, limit).map((deal) => (
                    <DealCard
                      key={deal.id}
                      deal={deal}
                      options={options}
                      now={now}
                      selected={selected.has(deal.id)}
                      active={deal.id === activeId}
                      onSelect={(on) => onSelect(deal.id, on)}
                      onOpen={() => onOpen(deal)}
                      onDragStart={(event) => {
                        event.dataTransfer.effectAllowed = "move";
                        event.dataTransfer.setData("text/plain", deal.id);
                        setDragging(deal);
                      }}
                    />
                  ))}
              {deals !== undefined && items.length === 0 ? <p className="px-1 py-3 text-center text-xs text-fg-subtle">No deals</p> : null}
              {items.length > limit ? (
                <Button size="sm" variant="ghost" onClick={() => setShown({ ...shown, [column.id]: limit + PAGE })}>
                  Show {formatNumber(Math.min(PAGE, items.length - limit))} more
                </Button>
              ) : null}
            </Stagger>
          </section>
        );
      })}
    </div>
  );
}
