import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";

export const MOMENTUM_LEGEND = [
  { key: "on_track", label: "On track", fill: "bg-success" },
  { key: "slowing", label: "Slowing", fill: "bg-warning" },
  { key: "stalled", label: "Stalled", fill: "bg-danger" },
] as const;

interface Counts {
  on_track: number;
  slowing: number;
  stalled: number;
}

/** On track, slowing and stalled as one bar, with the counts on hover and for screen readers. */
export function MomentumBar({ row }: { row: Counts }) {
  const total = row.on_track + row.slowing + row.stalled;
  if (!total) return <span className="text-xs text-fg-subtle">—</span>;
  const words = `${row.on_track} on track · ${row.slowing} slowing · ${row.stalled} stalled`;
  return (
    <Tooltip content={words}>
      <svg role="img" aria-label={words} viewBox="0 0 100 8" preserveAspectRatio="none" className="h-2 w-28 shrink-0">
        {MOMENTUM_LEGEND.reduce<{ at: number; parts: React.ReactNode[] }>(
          (acc, part) => {
            const width = (row[part.key] / total) * 100;
            if (width) acc.parts.push(<rect key={part.key} x={acc.at} width={Math.max(width - 1, 0.5)} height="8" rx="1" className={cn(part.key === "on_track" ? "fill-success" : part.key === "slowing" ? "fill-warning" : "fill-danger")} />);
            acc.at += width;
            return acc;
          },
          { at: 0, parts: [] },
        ).parts}
      </svg>
    </Tooltip>
  );
}
