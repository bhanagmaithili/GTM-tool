import type { TimelineSummary } from "@/shared/api/generated/model";

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** "6 people, 6 reached, 2 positive (touches 3 and 4), 1 not interested, 3 no reply yet" */
export function summaryLine(summary: TimelineSummary): string {
  const touches = summary.positive_touches;
  const where = touches.length ? ` (${touches.length === 1 ? "touch" : "touches"} ${touches.length > 1 ? `${touches.slice(0, -1).join(", ")} and ${touches[touches.length - 1]}` : touches[0]})` : "";
  const parts = [plural(summary.people, "person", "people"), `${summary.reached} reached`];
  if (summary.positive) parts.push(`${summary.positive} positive${where}`);
  if (summary.negative) parts.push(`${summary.negative} not interested`);
  if (summary.no_reply) parts.push(`${summary.no_reply} no reply yet`);
  return parts.join(", ");
}
