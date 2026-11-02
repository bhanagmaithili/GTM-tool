import { MessageCircle } from "lucide-react";

import { useGetZippyHealth } from "@/shared/api/generated/assistant/assistant";
import { Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";

const dayLabel = (day: string) => new Date(`${day}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

/** Ask Zippy's failed turns, a count per day this past week and what broke. Counts only: what people asked stays theirs. */
export function ZippyHealth() {
  const query = useGetZippyHealth({ query: { refetchInterval: 60_000 } });
  if (!query.data) return null;
  const { tools } = query.data;
  // Newest first, so a phone shows today without scrolling.
  const days = [...query.data.days].reverse();
  const today = days[0]?.failed ?? 0;
  const week = days.reduce((sum, day) => sum + day.failed, 0);
  return (
    <SettingsCard
      title="Ask Zippy"
      icon={<MessageCircle aria-hidden className="size-4 text-fg-muted" />}
      status={today ? <Tag color="red">{`${today} failed today`}</Tag> : week ? <Tag color="amber">{`${week} failed this week`}</Tag> : <Tag color="green">No failed answers</Tag>}
      description="A failed answer is one where a part of what Zippy reads broke, or it couldn't finish. People still get what worked. Counts only, never what was asked."
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[28rem] text-sm">
          <thead>
            <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
              {days.map((day) => (
                <th key={day.day} className="px-2 py-2 text-center font-medium first:pl-4 last:pr-4">
                  {dayLabel(day.day)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              {days.map((day) => (
                <td key={day.day} className="px-2 py-2 text-center text-xs tabular-nums first:pl-4 last:pr-4">
                  <span className={day.failed ? "font-medium text-danger" : "text-fg-muted"}>{day.failed}</span>
                  <span className="text-fg-subtle">{` of ${day.answers}`}</span>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      {tools.length ? (
        <p className="border-t border-line-subtle px-4 py-2 text-xs break-words text-fg-muted">{`What broke: ${tools.map((tool) => `${tool.tool.replace(/_/g, " ")} (${tool.failures})`).join(", ")}`}</p>
      ) : null}
    </SettingsCard>
  );
}
