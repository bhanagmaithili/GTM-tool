import { cn } from "@/shared/lib/cn";

/** Goal % colours (Rakesh, 21 Nov): under 50 red, 50 to 75 orange, above 75 green. The percentage is always there as text too, so colour is never the only signal. */
export function goalTone(percent: number): "danger" | "warning" | "success" {
  return percent < 50 ? "danger" : percent <= 75 ? "warning" : "success";
}

const COLOUR = { danger: "text-danger", warning: "text-warning", success: "text-success" } as const;
const WORD = { danger: "below 50%", warning: "50 to 75%", success: "above 75%" } as const;

export function GoalPercent({ percent }: { percent?: number | null }) {
  if (percent === null || percent === undefined) return <span>—</span>;
  const tone = goalTone(percent);
  return (
    <span className={cn("font-medium tabular-nums", COLOUR[tone])} title={WORD[tone]}>
      {Math.round(percent)}%
    </span>
  );
}

/** "3 of 4" under the Goal %: meetings booked of the period's target. */
export function goalSub(booked?: number, target?: number | null): string {
  return target ? `${booked ?? 0} of ${Number.isInteger(target) ? target : target.toFixed(1)}` : "";
}
