import type { EventProgress } from "@/shared/api/generated/model";
import { Card, CardBody, CardHeader } from "@/shared/ui";

function Bar({ label, done, total, percent }: { label: string; done: number; total: number; percent: number }) {
  return (
    <div className="text-sm">
      <div className="flex justify-between"><span>{label}</span><span className="text-fg-muted tabular-nums">{done} of {total}</span></div>
      <progress className="h-1.5 w-full accent-brand" aria-label={label} value={percent} max={100} />
    </div>
  );
}

const AREAS: Record<string, string> = { events: "Events", content: "Content", seo_aeo: "SEO and AEO", demand_gen: "Demand gen", abm: "ABM", finance: "Finance", other: "Everyone else" };

/** How far along the event is: overall, by stage and by area. */
export function ProgressPanel({ progress }: { progress: EventProgress }) {
  return (
    <Card data-tour="event-progress">
      <CardHeader title="Progress" />
      <CardBody className="space-y-3">
        <Bar label="Overall" {...progress.overall} />
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-2">{Object.entries(progress.by_stage).filter(([, value]) => value.total).map(([stage, value]) => <Bar key={stage} label={stage} {...value} />)}</div>
          <div className="space-y-2">{Object.entries(progress.by_area).map(([area, value]) => <Bar key={area} label={AREAS[area] ?? area} {...value} />)}</div>
        </div>
      </CardBody>
    </Card>
  );
}
