import { keepPreviousData } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, Maximize2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import type { DealOptions, TeamMember } from "@/shared/api/generated/model";
import { useGetDeal } from "@/shared/api/generated/deals/deals";
import { isApiError } from "@/shared/api/http";
import { formatNumber } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, EmptyState, ErrorState, Skeleton, Tooltip } from "@/shared/ui";
import { DealRecord } from "./DealRecord";
import type { DealTab } from "./dealTabs";

// Keys that type or pick: they keep J, K and Esc for themselves.
const TYPING = "input, textarea, select, [contenteditable='true'], [role='dialog'], [role='menu'], [role='listbox']";

interface Props {
  dealId: string;
  /** Where this deal sits in the pipeline as shown, for the step buttons. */
  position: { index: number; total: number } | null;
  /** The pipeline's own address (filters and view) without the open deal. */
  pipeline: string;
  options: DealOptions | undefined;
  team: TeamMember[] | undefined;
  onStep: (offset: 1 | -1) => void;
  onClose: () => void;
}

/** A deal opened from the pipeline, on the right, so reps can click through deals without losing the board. */
export function DealPeek({ dealId, position, pipeline, options, team, onStep, onClose }: Props) {
  const { data: me } = useMe();
  // The last deal stays up while the next one loads, so stepping doesn't flash.
  const deal = useGetDeal(dealId, { query: { placeholderData: keepPreviousData } });
  const [tab, setTab] = useState<DealTab>("overview");
  const scroller = useRef<HTMLDivElement>(null);
  const hasPrevious = Boolean(position && position.index > 0);
  const hasNext = Boolean(position && position.index < position.total - 1);

  useEffect(() => {
    scroller.current?.scrollTo({ top: 0 });
  }, [dealId]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      if ((event.target as HTMLElement | null)?.closest(TYPING)) return;
      if (event.key === "Escape") onClose();
      else if (event.key === "j" && hasNext) onStep(1);
      else if (event.key === "k" && hasPrevious) onStep(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hasNext, hasPrevious, onClose, onStep]);

  const toolbar = (
    <div className="mb-3 flex items-center gap-1 text-sm text-fg-muted">
      <Tooltip content="Previous deal (K)">
        <Button size="icon-sm" variant="ghost" aria-label="Previous deal" disabled={!hasPrevious} onClick={() => onStep(-1)}>
          <ChevronUp />
        </Button>
      </Tooltip>
      <Tooltip content="Next deal (J)">
        <Button size="icon-sm" variant="ghost" aria-label="Next deal" disabled={!hasNext} onClick={() => onStep(1)}>
          <ChevronDown />
        </Button>
      </Tooltip>
      {position ? (
        <span className="ml-1 tabular-nums">
          {formatNumber(position.index + 1)} of {formatNumber(position.total)}
        </span>
      ) : null}
      <span className="flex-1" />
      <Button size="sm" variant="ghost" asChild>
        <Link to={`/deals/${dealId}`} state={{ from: pipeline.slice("/deals".length) }}>
          <Maximize2 /> Open full page
        </Link>
      </Button>
      <Tooltip content="Close (Esc)">
        <Button size="icon-sm" variant="ghost" aria-label="Close deal" onClick={onClose}>
          <X />
        </Button>
      </Tooltip>
    </div>
  );

  let body;
  if (deal.data) {
    body = (
      <DealRecord
        deal={deal.data}
        options={options}
        team={team}
        me={me}
        back={{ to: pipeline, label: "Pipeline" }}
        panel={{ toolbar, tab, onTab: setTab, onDeleted: onClose }}
      />
    );
  } else if (deal.error) {
    const missing = isApiError(deal.error) && deal.error.status === 404;
    body = (
      <div className="flex flex-col gap-6 p-4">
        {toolbar}
        {missing ? (
          <EmptyState title="Deal not found" description="It may have been deleted. An admin can restore it from Settings → Trash." />
        ) : (
          <ErrorState title="Couldn't load this deal" action={<Button onClick={() => void deal.refetch()}>Try again</Button>} />
        )}
      </div>
    );
  } else {
    body = (
      <div className="flex flex-col gap-4 p-4">
        {toolbar}
        <Skeleton className="h-7 w-72" />
        <Skeleton className="h-4 w-56" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <aside
      data-ui=""
      aria-label="Deal preview"
      className="absolute inset-y-0 right-0 z-30 flex w-full flex-col border-l border-line bg-surface font-ui text-fg shadow-pop md:w-[min(46rem,calc(100%_-_18rem))]"
    >
      <div ref={scroller} className={deal.isPlaceholderData ? "min-h-0 flex-1 overflow-y-auto opacity-60 transition-opacity" : "min-h-0 flex-1 overflow-y-auto"}>
        {body}
      </div>
    </aside>
  );
}
