import { GraduationCap, MousePointerClick, Rocket, Users } from "lucide-react";

import { useGetTrainingReport } from "@/shared/api/generated/training/training";
import { ErrorState, Skeleton, Tag } from "@/shared/ui";
import { simulationById } from "@/features/training/catalog";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import type { SectionProps } from "@/features/settings/sectionProps";

const titleOf = (id: string) => simulationById(id)?.title ?? id;

/** Who's done what (spec 32.6). */
export function TrainingSection(_props: SectionProps) {
  const query = useGetTrainingReport();
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="The training report didn't load" />;
  const { users, simulations, releases, wrong_steps: wrongSteps } = query.data;
  const behind = users.filter((user) => user.outstanding.length);
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard title="By release" icon={<Rocket aria-hidden className="size-4 text-fg-muted" />}>
        <ul className="divide-y divide-line-subtle">
          {releases.map((release) => (
            <li key={release.version} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
              <span className="min-w-0 flex-1 basis-56 break-words text-fg">
                {release.version} {release.title} {release.required ? <Tag color="orange">Required</Tag> : null}
              </span>
              <span className="text-xs text-fg-muted tabular-nums">
                {release.done} of {release.people} people finished
              </span>
            </li>
          ))}
        </ul>
      </SettingsCard>
      <SettingsCard title="By person" icon={<Users aria-hidden className="size-4 text-fg-muted" />} description={behind.length ? `${behind.length} still have required simulations to do.` : "Everyone's done what's required of them."}>
        <ul className="divide-y divide-line-subtle">
          {users.map((user) => (
            <li key={user.user_id} className="flex flex-col gap-0.5 px-4 py-2 text-sm">
              <span className="flex flex-wrap items-center justify-between gap-2 text-fg">
                {user.name} <span className="text-xs text-fg-muted tabular-nums">{user.completed.length} completed</span>
              </span>
              {user.outstanding.length ? <span className="break-words text-xs text-fg-muted">Still to do: {user.outstanding.map(titleOf).join(", ")}</span> : null}
            </li>
          ))}
        </ul>
      </SettingsCard>
      <SettingsCard title="By simulation" icon={<GraduationCap aria-hidden className="size-4 text-fg-muted" />}>
        {simulations.length ? (
          <ul className="divide-y divide-line-subtle">
            {simulations.map((row) => (
              <li key={row.simulation_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-56 break-words text-fg">{titleOf(row.simulation_id)}</span>
                <span className="text-xs text-fg-muted tabular-nums">
                  {row.completed} completed, {row.started} started
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-4 py-3 text-sm text-fg-muted">Nobody's run one yet.</p>
        )}
      </SettingsCard>
      {wrongSteps.length ? (
        <SettingsCard title="Where people click wrongly" icon={<MousePointerClick aria-hidden className="size-4 text-fg-muted" />} description="These steps are worth a look: the screen or the instruction could be clearer.">
          <ul className="divide-y divide-line-subtle">
            {wrongSteps.map((row) => (
              <li key={`${row.simulation_id}-${row.step}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
                <span className="min-w-0 flex-1 basis-56 break-words text-fg">
                  {titleOf(row.simulation_id)}, step {row.step}
                </span>
                <span className="text-xs text-fg-muted tabular-nums">{row.wrong_clicks} wrong clicks</span>
              </li>
            ))}
          </ul>
        </SettingsCard>
      ) : null}
    </div>
  );
}
