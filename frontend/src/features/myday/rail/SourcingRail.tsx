import { runSummary, RUN_STATUS_LABEL } from "@/features/sourcing/runLabels";
import type { MotionOverview } from "@/shared/api/generated/model";
import { RailBlock } from "./RailBlock";

function line(motion: MotionOverview): string {
  const run = motion.active_run ?? motion.last_run;
  if (!run) return motion.schedule_on ? `Runs at ${motion.run_time}` : "The daily run is off";
  return [RUN_STATUS_LABEL[run.status], runSummary(run)].filter(Boolean).join(" · ");
}

/** How this morning's sourcing runs went, for someone who reviews what they publish. */
export function SourcingRail({ motions }: { motions: MotionOverview[] }) {
  if (!motions.length) return null;
  const running = motions.filter((motion) => motion.active_run).length;
  return (
    <RailBlock id="myday-sourcing" tour="myday-sourcing" label="Sourcing today" summary={running ? `${running} running` : `${motions.length} motions`}>
      <ul className="flex flex-col gap-1.5">
        {motions.map((motion) => (
          <li key={motion.motion} className="flex min-w-0 items-baseline gap-2 text-xs">
            <span className="shrink-0 font-medium text-fg">{motion.motion}</span>
            <span className="min-w-0 truncate text-fg-muted" title={line(motion)}>
              {line(motion)}
            </span>
          </li>
        ))}
      </ul>
    </RailBlock>
  );
}
