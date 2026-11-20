import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import {
  getGoogleSyncStatusQueryKey,
  useGoogleSyncBackfill,
  useGoogleSyncDryRun,
  useGoogleSyncReread,
  useGoogleSyncSaveKey,
  useGoogleSyncSettings,
  useGoogleSyncStatus,
  useGoogleSyncSwitch,
  useGoogleSyncTest,
} from "@/shared/api/generated/marketing-control-panel/marketing-control-panel";
import type { GoogleSyncBackfillResult, GoogleSyncRereadResult, GoogleSyncTestResult, GoogleSyncWeek } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { isStale } from "@/features/controlpanel/stale";
import { formatDateTime, formatDay, formatNumber } from "@/shared/lib/format";
import { Button, Card, CardBody, CardHeader, ErrorState, Field, Input, Skeleton, Textarea, toast } from "@/shared/ui";

const problem = (error: unknown, fallback: string) => (isApiError(error) ? error.message : fallback);

/** One plain line: when the Google sync last ran and how it went. Shows nothing until the sync has been turned on or has run. */
export function LastSynced() {
  const { data } = useGoogleSyncStatus();
  if (!data || (!data.enabled && !data.last_synced_at)) return null;
  if (!data.last_synced_at) return <p className="text-xs text-fg-muted">Google sync is on and has not run yet. It runs on Tuesdays.</p>;
  return (
    <p className="text-xs text-fg-muted">
      Last synced from Google: {formatDateTime(data.last_synced_at)}, week of {formatDay(data.last_week_start)}.{" "}
      {data.last_week_start && isStale(data.last_week_start, new Date(Date.now() - 7 * 86_400_000)) ? <span className="font-medium text-amber-700 dark:text-amber-400">Stale: older than last week's numbers. </span> : null}
      {data.last_status === "ok" ? "It worked." : `It failed: ${data.last_error ?? "see the Google card"}`}
    </p>
  );
}

function DryRunResult({ week }: { week: GoogleSyncWeek }) {
  return (
    <div role="status" className="flex flex-col gap-1 text-sm">
      <p className="font-medium text-fg">
        Dry run for the week of {formatDay(week.week_start)}: nothing was kept. {formatNumber(week.pages_read)} pages read, {formatNumber(week.pages_matched)} belong to an asset.
      </p>
      <p className="text-fg-muted">
        It would write {formatNumber(week.page_rows_written)} page numbers and {formatNumber(week.site_rows_written)} site numbers. Left alone because someone entered them: {formatNumber(week.page_rows_skipped_manual + week.site_rows_skipped_manual)}.
      </p>
      {week.unmatched.length ? (
        <p className="text-fg-muted">
          Pages no asset has (they still count in the site totals): {week.unmatched.slice(0, 5).map((u) => u.page).join(", ")}
          {week.unmatched.length > 5 ? " and more" : ""}.
        </p>
      ) : null}
    </div>
  );
}

/** Settings > Integrations, Google (Search Console + GA4): the key (write-only), Test connection, Dry run, On/Off and the last runs. Google is only ever read. */
export function GoogleSyncCard() {
  const queryClient = useQueryClient();
  const status = useGoogleSyncStatus();
  const [key, setKey] = useState("");
  const [tested, setTested] = useState<GoogleSyncTestResult | null>(null);
  const [dry, setDry] = useState<GoogleSyncWeek | null>(null);
  const saveKey = useGoogleSyncSaveKey();
  const test = useGoogleSyncTest();
  const dryRun = useGoogleSyncDryRun();
  const flip = useGoogleSyncSwitch();
  const settings = useGoogleSyncSettings();
  const [event, setEvent] = useState<string | null>(null);
  const backfill = useGoogleSyncBackfill();
  const [filled, setFilled] = useState<GoogleSyncBackfillResult | null>(null);
  const reread = useGoogleSyncReread();
  const [again, setAgain] = useState<GoogleSyncRereadResult | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getGoogleSyncStatusQueryKey() });
  const running = (status.data?.recent ?? []).some((r) => r.kind === "manual" && r.status === "running");
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void queryClient.invalidateQueries({ queryKey: getGoogleSyncStatusQueryKey() }), 5000);
    return () => clearInterval(timer);
  }, [running, queryClient]);

  if (status.isPending) return <Skeleton className="h-48 w-full" />;
  if (status.isError || !status.data) return <ErrorState title="The Google sync could not load" action={<Button size="sm" onClick={() => void status.refetch()}>Try again</Button>} />;
  const s = status.data;

  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-base font-medium text-fg">Google (Search Console + GA4)</h3>
      <Card>
        <CardHeader title={`Google sync is ${s.enabled ? "On" : "Off"}`} />
        <CardBody className="flex flex-col gap-3">
          <p className="text-sm text-fg-muted">
            Every Tuesday the CRM reads last week's Search Console ({s.gsc_site}) and GA4 ({s.ga4_property}) numbers and fills the results tiles and the Assets numbers, so nobody uploads them. Google is only read, never changed. A number someone uploaded or typed is never overwritten.
          </p>
          <LastSynced />
          <span className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant={s.enabled ? "secondary" : "primary"}
              disabled={flip.isPending || (!s.enabled && !s.has_key)}
              onClick={() => flip.mutate({ data: { enabled: !s.enabled } }, { onSuccess: () => void refresh(), onError: (e) => toast.error(problem(e, "Couldn't change the switch.")) })}
            >
              {s.enabled ? "Turn off" : "Turn on"}
            </Button>
            {!s.enabled && !s.has_key ? <span className="self-center text-xs text-fg-muted">Save the key first.</span> : null}
          </span>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Service account key" />
        <CardBody className="flex flex-col gap-3">
          <p className="text-sm text-fg-muted">
            Add the service account's email as a user of the Search Console property and the GA4 property, then paste its key file here. The key is kept sealed and is never shown again.
          </p>
          <p className="text-sm">{s.has_key ? `Key saved for ${s.service_account_email ?? "the service account"}.` : "No key saved."}</p>
          {!s.can_save_key ? <p className="text-sm text-warning">The CRM has no encryption key set, so a key cannot be saved safely. Ask whoever deploys to set it.</p> : null}
          <Field label="Key file (paste the whole JSON)">
            <Textarea rows={4} value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste to save or replace the key" autoComplete="off" spellCheck={false} />
          </Field>
          <span className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={!key.trim() || !s.can_save_key || saveKey.isPending}
              onClick={() =>
                saveKey.mutate(
                  { data: { key } },
                  {
                    onSuccess: () => {
                      setKey("");
                      setTested(null);
                      toast.success("Key saved");
                      void refresh();
                    },
                    onError: (e) => toast.error(problem(e, "Couldn't save that key.")),
                  },
                )
              }
            >
              Save key
            </Button>
          </span>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="ROI calculator completions" />
        <CardBody className="flex flex-col gap-3">
          <p className="text-sm text-fg-muted">The GA4 event name that means someone finished the ROI calculator. Empty means it is not counted. The weekly count goes to the Conversion numbers.</p>
          <Field label="GA4 event name">
            <Input value={event ?? s.calculator_event ?? ""} onChange={(e) => setEvent(e.target.value)} placeholder="for example roi_calculator_completed" />
          </Field>
          <span className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={event === null || settings.isPending} onClick={() => settings.mutate({ data: { calculator_event: event } }, { onSuccess: () => { setEvent(null); toast.success("Saved"); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't save.")) })}>
              Save
            </Button>
          </span>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Check it" />
        <CardBody className="flex flex-col gap-3">
          <span className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={!s.has_key || test.isPending} onClick={() => test.mutate(undefined, { onSuccess: setTested, onError: (e) => toast.error(problem(e, "Couldn't test.")) })}>
              Test connection
            </Button>
            <Button size="sm" variant="secondary" disabled={!s.has_key || dryRun.isPending} onClick={() => dryRun.mutate({ data: {} }, { onSuccess: setDry, onError: (e) => toast.error(problem(e, "Couldn't run the dry run.")) })}>
              Dry run
            </Button>
          </span>
          <p className="text-xs text-fg-muted">Test connection reads one small report from each Google service. Dry run reads last week and shows what would be written. Neither keeps anything.</p>
          {tested ? (
            <ul role="status" className="flex flex-col gap-1 text-sm">
              <li>Search Console: {tested.search_console === "ok" ? "working" : tested.search_console}</li>
              <li>GA4: {tested.ga4 === "ok" ? "working" : tested.ga4}</li>
            </ul>
          ) : null}
          {dry ? <DryRunResult week={dry} /> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Fill in past weeks" />
        <CardBody className="flex flex-col gap-3">
          <p className="text-sm text-fg-muted">Fills the last 12 finished weeks, three at a time, oldest first. Check first to see what the next weeks would write. Press Fill again until nothing is left. Safe to repeat.</p>
          <span className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={!s.has_key || backfill.isPending} onClick={() => backfill.mutate({ data: { weeks: 12, dry_run: true } }, { onSuccess: setFilled, onError: (e) => toast.error(problem(e, "Couldn't check.")) })}>
              Check the next weeks
            </Button>
            <Button
              size="sm"
              disabled={!s.has_key || backfill.isPending}
              onClick={() => backfill.mutate({ data: { weeks: 12, dry_run: false } }, { onSuccess: (r) => { setFilled(r); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't fill in the weeks.")) })}
            >
              Fill the next 3 weeks
            </Button>
          </span>
          <p className="text-sm text-fg-muted">Or read the site numbers of the last 2 finished weeks again now (GA4 and Search Console totals, the event counts, the listing referrals; not the per-page pass, so it takes seconds). It picks up numbers added since. Numbers someone typed or uploaded are never overwritten. One at a time. Safe to repeat.</p>
          <span className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={!s.has_key || reread.isPending || running}
              onClick={() => window.confirm("Read the last 2 finished weeks from Google again now? It only reads Google and rewrites the CRM's own synced numbers.") && reread.mutate(undefined, { onSuccess: (r) => { setAgain(r); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't read the weeks again.")) })}
            >
              Re-read the last 2 finished weeks now
            </Button>
          </span>
          {running ? <p role="status" className="text-sm text-fg">A re-read is running. This card updates itself when it finishes.</p> : null}
          {again ? (
            <div role="status" className="flex flex-col gap-1 text-sm">
              <p className="font-medium text-fg">Read {again.weeks.length} {again.weeks.length === 1 ? "week" : "weeks"}{again.weeks.length ? ` (${again.weeks.map((w) => formatDay(w)).join(", ")})` : ""}. Wrote {formatNumber(again.site_rows_written)} numbers; {formatNumber(again.site_rows_skipped_manual)} left alone because someone entered them.</p>
              {again.failed ? <p className="text-warning">Stopped: {again.failed} A task was left for a person.</p> : null}
            </div>
          ) : !running ? (
            <ul role="status" className="flex flex-col gap-1 text-sm">
              {s.recent.filter((r) => r.kind === "manual" && r.status !== "running").slice(0, 2).map((r, i) => (
                <li key={i}>Last re-read, week of {formatDay(r.week_start)}: {r.status === "ok" ? `${formatNumber(r.counts?.site_rows_written ?? 0)} numbers written, ${formatNumber(r.counts?.site_rows_skipped_manual ?? 0)} left alone because someone entered them (${formatDateTime(r.finished_at)}).` : `failed: ${r.error ?? "see the server log"}`}</li>
              ))}
            </ul>
          ) : null}
          {filled ? (
            <div role="status" className="flex flex-col gap-1 text-sm">
              {filled.missing === 0 ? <p>All 12 weeks are already in.</p> : filled.dry_run ? <p className="font-medium text-fg">Checked, nothing kept. {filled.missing} weeks are not in yet. The next {filled.previews.length} would write {formatNumber(filled.previews.reduce((n, w) => n + w.page_rows_written + w.site_rows_written, 0))} numbers.</p> : <p className="font-medium text-fg">Filled {filled.done.length} weeks. {filled.remaining} left.</p>}
              {filled.failed ? <p className="text-warning">Stopped: {filled.failed} A task was left for a person.</p> : null}
            </div>
          ) : null}
        </CardBody>
      </Card>

      {s.recent.length ? (
        <Card>
          <CardHeader title="Recent runs" />
          <CardBody>
            <ul className="flex flex-col gap-1 text-sm">
              {s.recent.map((r, i) => (
                <li key={`${r.week_start}-${r.finished_at}-${i}`}>
                  {formatDateTime(r.finished_at)}: week of {formatDay(r.week_start)}, {r.status}
                  {r.error ? `. ${r.error}` : ""}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
