import { useQuery } from "@tanstack/react-query";
import { Activity, RefreshCw } from "lucide-react";

import { jobHealth, type Job } from "@/shared/api/legacyAdmin";
import { formatRelative } from "@/shared/lib/format";
import { Button, EmptyState, ErrorState, Skeleton, Tag, type TagColor } from "@/shared/ui";
import type { SectionProps } from "../sectionProps";
import { SettingsCard } from "../ui/SettingsCard";
import { LinkedInHealth } from "./LinkedInHealth";
import { ZippyHealth } from "./ZippyHealth";

const STATE: Record<Job["staleness"], { label: string; color: TagColor; rank: number }> = {
  failing: { label: "Failing", color: "red", rank: 0 },
  stale: { label: "Late", color: "amber", rank: 1 },
  idle: { label: "Skipping", color: "blue", rank: 2 },
  unknown: { label: "No runs yet", color: "gray", rank: 3 },
  ok: { label: "Healthy", color: "green", rank: 4 },
};

const name = (job: Job) => job.beat_name.replace(/[-_]/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Every scheduled job: when it last ran, whether it did anything, and what failed. Problems first. */
export function HealthSection(_props: SectionProps) {
  const health = useQuery({ queryKey: ["settings-job-health"], queryFn: jobHealth, refetchInterval: 60_000 });
  if (health.isLoading) return <Skeleton className="h-96" />;
  if (health.error || !health.data) return <ErrorState title="Couldn't read job health" />;
  const jobs = [...health.data.jobs].sort((a, b) => STATE[a.staleness].rank - STATE[b.staleness].rank || a.beat_name.localeCompare(b.beat_name));
  const problems = jobs.filter((job) => job.staleness === "failing" || job.staleness === "stale").length;

  return (
    <div className="flex flex-col gap-4">
      <LinkedInHealth />
      <ZippyHealth />
      <SettingsCard
        title="Scheduled jobs"
        icon={<Activity aria-hidden className="size-4 text-fg-muted" />}
        status={problems ? <Tag color="red">{`${problems} need a look`}</Tag> : <Tag color="green">All running</Tag>}
        description="Late means a job hasn't run for over twice its interval; skipping means it ran but had nothing to do or was switched off."
        actions={
          <Button size="sm" variant="ghost" onClick={() => void health.refetch()} disabled={health.isFetching}>
            <RefreshCw className={health.isFetching ? "animate-spin" : undefined} /> Refresh
          </Button>
        }
      >
        {!jobs.length ? (
          <EmptyState title="No scheduled jobs reported yet" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-sm">
              <thead>
                <tr className="border-b border-line-subtle text-left text-xs text-fg-muted">
                  <th className="px-4 py-2 font-medium">Job</th>
                  <th className="px-2 py-2 font-medium">Runs</th>
                  <th className="px-2 py-2 font-medium">Last ran</th>
                  <th className="px-2 py-2 font-medium">State</th>
                  <th className="px-4 py-2 text-right font-medium">Runs · failed · skipped</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-subtle">
                {jobs.map((job) => (
                  <tr key={job.beat_name} className="align-top">
                    <td className="px-4 py-2">
                      <p className="text-fg">{name(job)}</p>
                      <p className="text-xs text-fg-subtle">{job.task}</p>
                    </td>
                    <td className="px-2 py-2 text-xs text-fg-muted">{job.schedule}</td>
                    <td className="px-2 py-2 text-xs text-fg-muted">
                      {job.last_run_at ? formatRelative(job.last_run_at) : "Never"}
                      {job.last_effective_at && job.last_effective_at !== job.last_run_at ? (
                        <span className="block">{`did work ${formatRelative(job.last_effective_at)}`}</span>
                      ) : null}
                    </td>
                    <td className="px-2 py-2">
                      <Tag color={STATE[job.staleness].color}>{STATE[job.staleness].label}</Tag>
                      {job.last_error ? <p className="mt-1 max-w-xs text-xs break-words text-danger">{job.last_error}</p> : null}
                      {!job.last_error && job.last_skip_reason ? <p className="mt-1 max-w-xs text-xs text-fg-muted">{job.last_skip_reason}</p> : null}
                    </td>
                    <td className="px-4 py-2 text-right text-xs text-fg-muted tabular-nums">{`${job.runs_total} · ${job.failures_total} · ${job.skips_total}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SettingsCard>
    </div>
  );
}
