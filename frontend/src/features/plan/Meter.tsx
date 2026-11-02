import { cn } from "@/shared/lib/cn";
import { tone } from "./planFormat";

const FILL = { success: "fill-success", warning: "fill-warning", danger: "fill-danger", muted: "fill-fg-subtle" } as const;

interface Props {
  /** Percent of the target reached. */
  percent: number | null | undefined;
  /** Lines to mark on the bar, in percent of the target (the plan's bands). */
  marks?: number[];
  /** Where green starts. */
  line?: number;
  /** No amber or red on the way there: for where red means only "overdue". */
  quiet?: boolean;
  className?: string;
}

/** How far along a target someone is, with the plan's lines marked. Past 100% the bar stays full. */
export function Meter({ percent, marks = [], line = 100, quiet = false, className }: Props) {
  const width = Math.min(100, Math.max(percent ?? 0, percent ? 2 : 0));
  const reading = tone(percent, line);
  return (
    <svg aria-hidden viewBox="0 0 100 6" preserveAspectRatio="none" className={cn("h-1.5 w-full", className)}>
      <rect width="100" height="6" rx="3" className="fill-surface-overlay" />
      <rect width={width} height="6" rx="3" className={FILL[quiet && reading !== "success" ? "muted" : reading]} />
      {marks
        .filter((mark) => mark > 0 && mark < 100)
        .map((mark) => (
          <rect key={mark} x={mark - 0.3} width="0.6" height="6" className="fill-fg-muted" />
        ))}
    </svg>
  );
}
