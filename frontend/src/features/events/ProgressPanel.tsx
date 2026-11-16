import type { EventProgress } from "@/shared/api/generated/model";
import { humanise } from "./logistics/shared";

function Bar({ label, done, total, percent }: { label: string; done: number; total: number; percent: number }) {
  return (
    <div className="min-w-0 text-sm">
      <div className="flex flex-wrap justify-between gap-x-3"><span className="min-w-0 break-words">{label}</span><span className="shrink-0 text-fg-muted tabular-nums">{done} of {total}</span></div>
      <progress className="h-1.5 w-full accent-brand" aria-label={label} value={percent} max={100} />
    </div>
  );
}

export const AREAS: Record<string, string> = { events: "Events", content: "Content", seo_aeo: "SEO and AEO", demand_gen: "Demand gen", abm: "ABM", finance: "Finance", other: "Everyone else" };

/** The words for the section header: "7 of 16 done". */
export function progressDone(progress: EventProgress): string {
  return `${progress.overall.done} of ${progress.overall.total} done`;
}

/** How far along the event is: overall, by stage and by area, in one column. The section around it carries the title. */
export function ProgressPanel({ progress, stageLabels }: { progress: EventProgress; stageLabels?: Record<string, string> }) {
  const stages = Object.entries(progress.by_stage).filter(([, value]) => value.total);
  const areas = Object.entries(progress.by_area);
  return (
    <div data-tour="event-progress" className="flex min-w-0 flex-col gap-3">
      <Bar label="Overall" {...progress.overall} />
      {stages.length ? <div className="space-y-2"><h3 className="text-xs font-medium text-fg-muted">By stage</h3>{stages.map(([stage, value]) => <Bar key={stage} label={stageLabels?.[stage] ?? stage} {...value} />)}</div> : null}
      {areas.length ? <div className="space-y-2"><h3 className="text-xs font-medium text-fg-muted">By area</h3>{areas.map(([area, value]) => <Bar key={area} label={AREAS[area] ?? humanise(area)} {...value} />)}</div> : null}
    </div>
  );
}
