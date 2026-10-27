import { cn } from "@/shared/lib/cn";
import { Tooltip } from "@/shared/ui";

export interface BarRow {
  key: string;
  label: string;
  value: number;
  /** The value as shown, e.g. "$1.2M". */
  display: string;
  /** A second figure beside it, e.g. "14 deals". */
  secondary?: string;
  /** Hover text with the full figures. */
  hint?: string;
  onOpen?: () => void;
}

/** Ranked horizontal bars, one series: the length is the number, the label and value sit beside it. */
export function BarList({ rows, emptyText = "Nothing to show", tone = "accent" }: { rows: BarRow[]; emptyText?: string; tone?: "accent" | "danger" | "success" }) {
  const max = Math.max(...rows.map((row) => row.value), 0);
  if (!rows.length || max === 0) return <p className="py-6 text-center text-sm text-fg-muted">{emptyText}</p>;
  const fill = { accent: "fill-accent", danger: "fill-danger", success: "fill-success" }[tone];
  return (
    <ul className="flex flex-col">
      {rows.map((row) => {
        const width = (row.value / max) * 100;
        const content = (
          <>
            <span className="truncate text-sm text-fg">{row.label}</span>
            <svg aria-hidden viewBox="0 0 100 8" preserveAspectRatio="none" className="order-last col-span-3 h-2 w-full sm:order-none sm:col-span-1">
              <rect width="100" height="8" rx="2" className="fill-surface-overlay" />
              <rect width={Math.max(width, row.value ? 1.5 : 0)} height="8" rx="2" className={fill} />
            </svg>
            <span className="text-right text-sm font-medium text-fg tabular-nums">{row.display}</span>
            <span className="text-right text-xs text-fg-muted tabular-nums">{row.secondary ?? ""}</span>
          </>
        );
        const grid =
          "grid w-full grid-cols-[minmax(0,1fr)_auto_4.5rem] items-center gap-x-3 gap-y-1 rounded-md px-2 py-1.5 text-left sm:grid-cols-[minmax(6rem,11rem)_minmax(0,1fr)_auto_4.5rem]";
        const item = row.onOpen ? (
          <button
            type="button"
            onClick={row.onOpen}
            disabled={!row.value}
            className={cn(grid, "transition-colors hover:bg-surface-raised disabled:cursor-default disabled:hover:bg-transparent")}
          >
            {content}
          </button>
        ) : (
          <div className={grid}>{content}</div>
        );
        return <li key={row.key}>{row.hint ? <Tooltip content={row.hint}>{item}</Tooltip> : item}</li>;
      })}
    </ul>
  );
}
