import type { SendingSettings, SequenceSettings } from "@/shared/api/generated/model";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** [0, 1, 2, 3, 4] → "Mon–Fri"; [0, 2, 4] → "Mon, Wed and Fri". Monday is 0, as the server counts. */
export function daysText(days: number[]): string {
  const sorted = [...new Set(days)].filter((day) => day >= 0 && day < 7).sort((a, b) => a - b);
  if (!sorted.length) return "no days";
  if (sorted.length === 7) return "every day";
  const consecutive = sorted.every((day, index) => index === 0 || day === sorted[index - 1] + 1);
  if (consecutive && sorted.length > 2) return `${DAY_NAMES[sorted[0]]}–${DAY_NAMES[sorted[sorted.length - 1]]}`;
  return joinWith(sorted.map((day) => DAY_NAMES[day]), "and");
}

export function joinWith(items: string[], word: "and" | "or"): string {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} ${word} ${items[items.length - 1]}`;
}

/** The sequence's own rules where it has them, the workspace's otherwise. */
export function effectiveRules(own: SequenceSettings, workspace: SendingSettings | undefined) {
  return {
    start: own.window_start ?? workspace?.window_start ?? "09:00",
    end: own.window_end ?? workspace?.window_end ?? "17:00",
    days: own.days ?? workspace?.days ?? [0, 1, 2, 3, 4],
    company: (own.reply_scope ?? workspace?.reply_scope) === "company",
    meeting: own.stop_on_meeting !== false,
    deal: own.stop_on_deal !== false,
  };
}
