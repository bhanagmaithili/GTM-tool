import { BarChart3, PhoneCall } from "lucide-react";

import type { ActivityBucket } from "@/shared/api/legacyDashboard";
import { ChartCard } from "./charts/ChartCard";
import { ColumnChart } from "./charts/ColumnChart";
import { SERIES_COLORS } from "./charts/series";

// Calls keep the same hue in both charts.
const MIX = [
  { key: "calls", label: "Calls", color: SERIES_COLORS[0] },
  { key: "emails", label: "Emails", color: SERIES_COLORS[1] },
  { key: "linkedin_reachouts", label: "LinkedIn", color: SERIES_COLORS[2] },
  { key: "meetings", label: "Meetings", color: SERIES_COLORS[3] },
] as const;

const QUALITY = [
  { key: "calls", label: "Calls", color: SERIES_COLORS[0] },
  { key: "connected_calls", label: "Connected", color: SERIES_COLORS[4] },
] as const;

interface Props {
  weeks: ActivityBucket[];
  granularity: "day" | "week";
  /** The rep's weekly connected-call target, if one is set. */
  target: number | null;
}

/** One rep's outreach over the period: the channel mix, and how many calls connected. */
export function RepCharts({ weeks, granularity, target }: Props) {
  const data = weeks.map((week) => ({ ...week, short: week.label.replace("Week of ", "") }));
  const unit = granularity === "day" ? "Day" : "Week";
  const goal = target && granularity === "week" ? { value: target, label: `Target ${target}` } : undefined;
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <ChartCard
        title={`${granularity === "day" ? "Daily" : "Weekly"} outreach mix`}
        icon={<BarChart3 aria-hidden className="size-4 text-fg-muted" />}
        hint={`Calls, emails, LinkedIn touches and meetings per ${unit.toLowerCase()}: where the effort went, and when.`}
        table={{ columns: [unit, ...MIX.map((item) => item.label)], rows: weeks.map((week) => [week.label, ...MIX.map((item) => week[item.key])]) }}
      >
        <ColumnChart data={data} xKey="short" series={[...MIX]} stacked />
      </ChartCard>
      <ChartCard
        title="Call quality"
        icon={<PhoneCall aria-hidden className="size-4 text-fg-muted" />}
        hint={`Calls made and calls connected per ${unit.toLowerCase()}.${goal ? ` The line is the rep's weekly connected-call target (${target}).` : ""}`}
        table={{ columns: [unit, "Calls", "Connected", "Live"], rows: weeks.map((week) => [week.label, week.calls, week.connected_calls, week.live_calls]) }}
      >
        <ColumnChart data={data} xKey="short" series={[...QUALITY]} target={goal} />
      </ChartCard>
    </div>
  );
}
