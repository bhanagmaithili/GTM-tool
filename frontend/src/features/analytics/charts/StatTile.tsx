import { ChevronRight } from "lucide-react";
import type { MouseEvent, ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";
import type { Delta } from "./delta";

interface Props {
  label: string;
  value: string;
  /** What the number counts, in one sentence: shown on hover so nobody misreads it. */
  hint?: string;
  delta?: Delta;
  /** The comparison, e.g. "3 in the previous 30 days". */
  previous?: string;
  /** A line under the value: a count, a share, a target. */
  detail?: ReactNode;
  tone?: "default" | "good" | "warn" | "bad";
  /** Grey the value: too few cases to lean on. */
  muted?: boolean;
  onOpen?: () => void;
  /** The tile holds links of its own in `detail`: only the value opens the list, so no link sits inside another. */
  splitLinks?: boolean;
  /** The page listing exactly what this number counts. */
  to?: string;
  className?: string;
}

const TONES = {
  default: "border-line",
  good: "border-success/40",
  warn: "border-warning/40",
  bad: "border-danger/40",
};

export function DeltaBadge({ delta, previous }: { delta: Delta; previous?: string }) {
  if (delta.kind === "none") return null;
  const color = delta.good === null ? "text-fg-muted" : delta.good ? "text-success" : "text-danger";
  const badge = <span className={cn("text-xs font-medium tabular-nums", color)}>{delta.text}</span>;
  return previous ? <Tooltip content={previous}>{badge}</Tooltip> : badge;
}

/** One number that matters: what it is, how it moved against the previous period, and the records behind it. */
export function StatTile({ label, value, hint, delta, previous, detail, tone = "default", muted, onOpen, splitLinks, to, className }: Props) {
  if (splitLinks) {
    const figure = <span className={cn("mt-1 block text-2xl font-semibold tracking-tight", muted ? "text-fg-muted" : "text-fg")}>{value}</span>;
    const opened = to ? (
      <Link to={to} className="block rounded-sm after:absolute after:inset-0 after:content-[''] hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        {figure}
      </Link>
    ) : onOpen ? (
      <button type="button" onClick={onOpen} className="block rounded-sm text-left hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        {figure}
      </button>
    ) : (
      figure
    );
    // The whole card opens what the figure opens (a ">" on a card promises that): a click anywhere on it, except on a link or button of its own in the detail line. The figure stays the keyboard target.
    const openCard = onOpen && !to ? (event: MouseEvent<HTMLDivElement>) => { if (!(event.target as HTMLElement).closest("button, a")) onOpen(); } : undefined;
    const split = (
      <div onClick={openCard} className={cn("group relative rounded-lg border bg-surface px-3.5 py-3 text-left", openCard || to ? "cursor-pointer transition-colors hover:bg-surface-raised" : "", TONES[tone], className)}>
        <span className="flex items-center justify-between gap-2">
          <span className="truncate text-xs text-fg-muted">{label}</span>
          {delta ? <DeltaBadge delta={delta} previous={previous} /> : null}
          {onOpen || to ? <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle group-hover:text-fg" /> : null}
        </span>
        {opened}
        {detail ? <span className="relative mt-1 block text-xs text-fg-muted">{detail}</span> : null}
      </div>
    );
    return hint ? <Tooltip content={hint}>{split}</Tooltip> : split;
  }
  const body = (
    <>
      <span className="flex items-center justify-between gap-2">
        <span className="truncate text-xs text-fg-muted">{label}</span>
        {delta ? <DeltaBadge delta={delta} previous={previous} /> : null}
      </span>
      <span className={cn("mt-1 block text-2xl font-semibold tracking-tight", muted ? "text-fg-muted" : "text-fg")}>{value}</span>
      {detail || onOpen || to ? (
        <span className="mt-1 flex items-center justify-between gap-2 text-xs text-fg-muted">
          <span className="min-w-0 truncate">{detail}</span>
          {onOpen || to ? <ChevronRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle group-hover:text-fg" /> : null}
        </span>
      ) : null}
    </>
  );
  const box = cn("group rounded-lg border bg-surface px-3.5 py-3 text-left", TONES[tone], className);
  const hover = cn(box, "transition-colors hover:bg-surface-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring");
  const tile = to ? (
    <Link to={to} className={cn(hover, "block")}>
      {body}
    </Link>
  ) : onOpen ? (
    <button type="button" onClick={onOpen} className={hover}>
      {body}
    </button>
  ) : (
    <div className={box}>{body}</div>
  );
  return hint ? <Tooltip content={hint}>{tile}</Tooltip> : tile;
}
