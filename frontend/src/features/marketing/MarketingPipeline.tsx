import { TrendingUp } from "lucide-react";

import type { StageTile } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { money } from "@/shared/lib/money";
import { Card, CardBody, CardHeader, CountUp, Tooltip } from "@/shared/ui";

interface Props {
  tiles: StageTile[];
  wonValue: number;
  phrase: string;
  onOpen: (tile: StageTile) => void;
}

/** What marketing's deals did in the range: each stage they reached for the first time, counted the way Sales Analytics counts. */
export function MarketingPipeline({ tiles, wonValue, phrase, onOpen }: Props) {
  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-1.5"
        title={
          <span className="inline-flex items-center gap-2">
            <TrendingUp aria-hidden className="size-4 text-fg-muted" /> Pipeline from marketing
          </span>
        }
        actions={
          <Tooltip content="Deals flagged as marketing leads or sitting on a Marketing Inbound account. A deal counts the first time it reaches a stage in the range.">
            <span className="text-xs text-fg-subtle">Stages reached {phrase}</span>
          </Tooltip>
        }
      />
      <CardBody>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          {tiles.map((tile) => (
            <button
              key={tile.key}
              type="button"
              disabled={!tile.count}
              onClick={() => onOpen(tile)}
              className={cn(
                "rounded-lg border border-line px-3 py-2 text-left motion-press hover:border-fg-subtle/40 hover:bg-surface-hover focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                "disabled:cursor-default disabled:hover:border-line disabled:hover:bg-transparent",
                tile.key === "closed_won" && "border-success/40",
              )}
            >
              <span className="block truncate text-xs text-fg-muted">{tile.label}</span>
              <CountUp value={tile.count} className={cn("block text-lg font-semibold tracking-tight", tile.count ? "text-fg" : "text-fg-subtle")} />
            </button>
          ))}
          <div className="rounded-lg border border-success/40 bg-success/5 px-3 py-2">
            <span className="block text-xs text-fg-muted">Won value</span>
            <span className="block text-lg font-semibold tracking-tight text-fg tabular-nums">{money(wonValue)}</span>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
