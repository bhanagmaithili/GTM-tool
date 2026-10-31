import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Database, Play, Rocket, Square, TriangleAlert, Undo2 } from "lucide-react";
import { useState } from "react";

import type { JobView, MigrationOverview } from "@/shared/api/generated/model";
import {
  changeMigrationSettings, confirmMigrationSnapshot, getGetMigrationQueryKey, resumeMigrationJob, stopAllMigrationJobs, stopMigrationJob, undoMigrationBatch, useGetMigration,
} from "@/shared/api/generated/migration/migration"; // prettier-ignore
import { isApiError } from "@/shared/api/http";
import { formatDateTime } from "@/shared/lib/format";
import { Badge, Button, Dialog, ErrorState, Field, Input, Skeleton, Switch, toast } from "@/shared/ui";
import type { SectionProps } from "@/features/settings/sectionProps";
import { SettingRow, SettingsCard } from "@/features/settings/ui/SettingsCard";
import { CreditGuards } from "./CreditGuards";
import { DoneMeans, MigrationLinkedIn } from "./MigrationLinkedIn";
import { MigrationExisting } from "./MigrationExisting";
import { JobReport } from "./MigrationReport";
import { MigrationStarts } from "./MigrationStarts";
import { MigrationStudio } from "./MigrationStudio";
import { MigrationSheets } from "./MigrationSheets";

const STATUS: Record<string, { label: string; tone: "neutral" | "info" | "success" | "warning" | "danger" }> = {
  not_started: { label: "Not started", tone: "neutral" },
  dry_run_done: { label: "Dry run done", tone: "info" },
  running: { label: "Running", tone: "info" },
  paused_budget: { label: "Paused: budget", tone: "warning" },
  stopped: { label: "Stopped", tone: "danger" },
  done: { label: "Done", tone: "success" },
};

const countsLine = (counts: Record<string, unknown>) =>
  Object.entries(counts)
    .filter(([, value]) => typeof value === "number" && value !== 0)
    .map(([key, value]) => `${key.replace(/_/g, " ")}: ${String(value)}`)
    .join(", ");

/** How long a job took, for the rehearsal's notes (spec 31.15). */
const QUIET_MINUTES = 10;

/** A tick runs every two minutes and says so as it goes, so this long without one means there's no worker. */
function workerIsQuiet(view: MigrationOverview): boolean {
  const seen = view.last_tick_at ?? view.snapshot_confirmed_at;
  return Boolean(view.snapshot_confirmed_at && seen && Date.now() - new Date(seen).getTime() > QUIET_MINUTES * 60_000);
}

function took(job: JobView): string | null {
  if (!job.started_at || !job.finished_at) return null;
  const seconds = Math.round((new Date(job.finished_at).getTime() - new Date(job.started_at).getTime()) / 1000);
  if (seconds <= 0) return null;
  return seconds < 90 ? `${seconds} seconds` : `${Math.round(seconds / 60)} minutes`;
}

function JobRow({ job, onAct }: { job: JobView; onAct: (work: () => Promise<MigrationOverview>) => void }) {
  const status = STATUS[job.status] ?? STATUS.not_started;
  const done = countsLine(job.counts);
  const report = countsLine(job.report);
  return (
    <li className="flex flex-col gap-1 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs text-fg-muted">{job.key}</span>
        <span className="font-medium text-fg">{job.label}</span>
        <Badge tone={status.tone}>{status.label}</Badge>
        {job.studio ? <span className="text-xs text-fg-muted">Agent Studio</span> : null}
        <span className="ml-auto flex gap-1">
          {job.can_stop ? (
            <Button size="sm" variant="ghost" onClick={() => onAct(() => stopMigrationJob(job.key))}>
              <Square aria-hidden className="size-3.5" /> Stop
            </Button>
          ) : null}
          {job.can_resume ? (
            <Button size="sm" onClick={() => onAct(() => resumeMigrationJob(job.key))}>
              <Play aria-hidden className="size-3.5" /> Resume
            </Button>
          ) : null}
        </span>
      </div>
      <p className="text-xs text-fg-muted">{job.what}</p>
      {report ? <p className="text-xs break-words text-fg-muted">Dry run: {report}</p> : null}
      {done ? <p className="text-xs break-words text-fg">{done}</p> : null}
      {job.stop_reason ? <p className="text-xs break-words text-danger">{job.stop_reason}</p> : null}
      <JobReport job={job} />
      {job.finished_at ? <p className="text-xs text-fg-muted">Finished {formatDateTime(job.finished_at)}{took(job) ? `, in ${took(job)}` : ""}</p> : job.started_at ? <p className="text-xs text-fg-muted">Started {formatDateTime(job.started_at)}</p> : null}
    </li>
  );
}

function StopLines({ view, busy, onSave }: { view: MigrationOverview; busy: boolean; onSave: (work: () => Promise<MigrationOverview>) => void }) {
  const [percent, setPercent] = useState(String(view.merge_stop_percent));
  const [group, setGroup] = useState(String(view.merge_stop_group));
  const [drafts, setDrafts] = useState(String(view.drafts_per_rep_per_day));
  const [crossDomain, setCrossDomain] = useState(view.merge_stop_cross_domain);
  const numbers = { merge_stop_percent: Number(percent), merge_stop_group: Number(group), drafts_per_rep_per_day: Number(drafts) };
  const body = { ...numbers, merge_stop_cross_domain: crossDomain };
  const valid = Object.values(numbers).every((value) => Number.isInteger(value) && value > 0);
  return (
    <SettingsCard title="Stop lines" icon={<Square aria-hidden className="size-4 text-fg-muted" />} description="The dedupe stops before merging if its dry run goes over these, so someone can read the report first.">
      <div className="flex flex-wrap items-end gap-2 px-4 py-3">
        <Field label="Most contacts merged away (%)" className="w-44">
          <Input type="number" inputMode="numeric" value={percent} onChange={(event) => setPercent(event.target.value)} />
        </Field>
        <Field label="Biggest merge group" className="w-36">
          <Input type="number" inputMode="numeric" value={group} onChange={(event) => setGroup(event.target.value)} />
        </Field>
        <Field label="New drafts per rep per day" className="w-44">
          <Input type="number" inputMode="numeric" value={drafts} onChange={(event) => setDrafts(event.target.value)} />
        </Field>
        <Button disabled={busy || !valid} onClick={() => onSave(() => changeMigrationSettings(body))}>
          Save
        </Button>
        <label className="flex w-full items-center gap-2 text-xs text-fg">
          <Switch checked={crossDomain} onChange={setCrossDomain} label="Stop on a merge across company domains" />
          <span className="min-w-0 flex-1 break-words">Stop on a merge across company domains with no matching LinkedIn link. Turned off, those records stay unmerged and listed in the report.</span>
        </label>
      </div>
    </SettingsCard>
  );
}

/** Every job from M0 to M10: where it stands, what it did, and the few things a person decides. */
export function MigrationSection(_props: SectionProps) {
  const queryClient = useQueryClient();
  const query = useGetMigration({ query: { refetchInterval: 15_000 } });
  const [note, setNote] = useState("");
  const [undoing, setUndoing] = useState<string | null>(null);
  const [stoppingAll, setStoppingAll] = useState(false);
  const [busy, setBusy] = useState(false);
  if (query.isLoading) return <Skeleton className="h-96" />;
  if (query.error || !query.data) return <ErrorState title="The migration didn't load" />;
  const view = query.data;
  const act = async (work: () => Promise<MigrationOverview>, done?: string) => {
    setBusy(true);
    try {
      queryClient.setQueryData(getGetMigrationQueryKey(), await work());
      if (done) toast.success(done);
      setUndoing(null);
      setStoppingAll(false);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  };
  const confirmed = Boolean(view.snapshot_confirmed_at);
  return (
    <div className="flex flex-col gap-4">
      <SettingsCard title="Database snapshot" icon={<Database aria-hidden className="size-4 text-fg-muted" />} status={confirmed ? <Badge tone="success">Confirmed</Badge> : <Badge tone="warning">Waiting</Badge>} description="Nothing changes until someone says a snapshot exists. After that, the CRM-only jobs run by themselves.">
        {confirmed ? (
          <SettingRow label="Confirmed" description={`${view.snapshot_note ?? ""} ${view.snapshot_confirmed_by ? `By ${view.snapshot_confirmed_by.name}, ` : ""}${view.snapshot_confirmed_at ? formatDateTime(view.snapshot_confirmed_at) : ""}.`}>
            <CheckCircle2 aria-hidden className="size-4 text-success" />
          </SettingRow>
        ) : (
          <div className="flex flex-wrap items-end gap-2 px-4 py-3">
            <Field label="Where the snapshot is" className="min-w-0 flex-1 basis-64">
              <Input value={note} placeholder="Azure backup taken 31 Oct 21:00 PT" onChange={(event) => setNote(event.target.value)} />
            </Field>
            <Button variant="primary" disabled={busy || note.trim().length < 3} onClick={() => void act(() => confirmMigrationSnapshot({ note: note.trim() }), "Snapshot confirmed")}>
              Confirm snapshot
            </Button>
          </div>
        )}
      </SettingsCard>
      {workerIsQuiet(view) ? (
        <p role="alert" className="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <span className="min-w-0 break-words">No worker has run these jobs since {formatDateTime(view.last_tick_at ?? view.snapshot_confirmed_at ?? "")}. Anything marked running isn't moving until one's back, and it carries on from where it stopped.</span>
        </p>
      ) : null}
      <SettingsCard
        tour="migration-jobs"
        title="Jobs"
        icon={<Rocket aria-hidden className="size-4 text-fg-muted" />}
        description="M6 to M8 spend credits, so each waits for its own start button below."
      >
        <ul className="divide-y divide-line-subtle">
          {view.jobs.map((job) => (
            <JobRow key={job.key} job={job} onAct={(work) => void act(work)} />
          ))}
        </ul>
      </SettingsCard>
      <MigrationSheets view={view} confirmed={confirmed} />
      <MigrationExisting view={view} confirmed={confirmed} busy={busy} onAct={(work, done) => void act(work, done)} />
      <MigrationStarts view={view} busy={busy} onAct={act} />
      <MigrationStudio view={view} busy={busy} onAct={(work) => void act(work)} />
      <CreditGuards />
      <MigrationLinkedIn view={view} busy={busy} onAct={(work) => void act(work, "Saved")} />
      <DoneMeans view={view} />
      <StopLines key={`${view.merge_stop_percent}-${view.merge_stop_group}-${view.merge_stop_cross_domain}-${view.drafts_per_rep_per_day}`} view={view} busy={busy} onSave={(work) => void act(work, "Saved")} />
      <SettingsCard title="Batches" icon={<Undo2 aria-hidden className="size-4 text-fg-muted" />} description="Everything one go of a job changed. Undoing puts it all back, including contacts it merged.">
        {view.batches.length ? (
          <ul className="divide-y divide-line-subtle">
            {view.batches.map((batch) => (
              <li key={batch.id} className="flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
                <span className="font-mono text-xs text-fg-muted">{batch.job_key}</span>
                <span className="min-w-0 flex-1 basis-48 break-words text-fg">{batch.label}</span>
                <span className="text-xs text-fg-muted tabular-nums">{batch.changes} changes</span>
                {batch.status === "undone" ? (
                  <Badge tone="neutral">Undone</Badge>
                ) : (
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => setUndoing(batch.id)}>
                    <Undo2 aria-hidden className="size-3.5" /> Undo batch
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="px-4 py-3 text-sm text-fg-muted">Nothing's been changed yet.</p>
        )}
      </SettingsCard>
      {confirmed ? (
        <div className="flex justify-end">
          <Button variant="ghost" className="text-danger" disabled={busy} onClick={() => setStoppingAll(true)}>
            Stop all jobs
          </Button>
        </div>
      ) : null}
      <Dialog
        open={stoppingAll}
        onOpenChange={setStoppingAll}
        title="Stop every job?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setStoppingAll(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void act(() => stopAllMigrationJobs(), "All jobs stopped")}>
              Stop all jobs
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">Nothing new starts, and Rakesh and DK get an email. Runs already in Studio finish. Each job can be resumed on its own.</p>
      </Dialog>
      <Dialog
        open={undoing !== null}
        onOpenChange={(open) => !open && setUndoing(null)}
        title="Undo this batch?"
        footer={
          <>
            <Button variant="ghost" onClick={() => setUndoing(null)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={busy} onClick={() => void act(() => undoMigrationBatch(undoing ?? ""), "Batch undone")}>
              Undo batch
            </Button>
          </>
        }
      >
        <p className="text-sm text-fg">Everything it created goes, and everything it changed or merged goes back. Changes people made to other fields since then stay.</p>
      </Dialog>
    </div>
  );
}
