import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getListToolConnectionsQueryKey,
  useDryRunTool,
  useListToolConnections,
  useRefreshTool,
  useSaveToolValues,
  useSwitchTool,
  useTestToolConnection,
} from "@/shared/api/generated/marketing-tool-connections/marketing-tool-connections";
import type { ToolConnectionView, ToolDryRunResult, ToolTestResult } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatDay, formatNumber } from "@/shared/lib/format";
import { Badge, Button, ErrorState, Field, Input, Skeleton, toast } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { BrevoLists } from "./BrevoLists";
import { GoogleSyncCard } from "./GoogleSyncCard";
import { RedditConnect } from "./RedditConnect";
import { RecotapFeedCard } from "./RecotapFeedCard";
import { RecotapTierCard } from "./RecotapTierCard";
import { TestScopeLine } from "./TestScopeLine";

const formatIst = (value: string) => new Date(value).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true }) + " IST";
const problem = (error: unknown, fallback: string) => (isApiError(error) ? error.message : fallback);

function Tool({ tool, canSave }: { tool: ToolConnectionView; canSave: boolean }) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [tested, setTested] = useState<ToolTestResult | null>(null);
  const [dry, setDry] = useState<ToolDryRunResult | null>(null);
  const [days, setDays] = useState(7); // lead forms only: how far back a dry run looks
  const leadForms = tool.tool === "linkedin_leads";
  const save = useSaveToolValues();
  const test = useTestToolConnection();
  const dryRun = useDryRunTool();
  const flip = useSwitchTool();
  const refreshNow = useRefreshTool();
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListToolConnectionsQueryKey() });
  const sent = Object.fromEntries(Object.entries(typed).filter(([, v]) => v.trim()));
  const hasSecretToSave = tool.fields.some((f) => f.secret && sent[f.name]);

  return (
    <SettingsCard
      title={tool.label}
      status={tool.enabled ? <Badge tone="success">On</Badge> : <Badge tone="neutral">Off</Badge>}
      description={tool.about}
    >
      <div className="flex flex-col gap-3">
        {tool.fields.map((f) => (
          <Field key={f.name} label={f.label}>
            <Input
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              value={typed[f.name] ?? (f.secret ? "" : (f.value ?? ""))}
              placeholder={f.secret ? (f.saved ? "Saved. Type to replace it." : "Paste the key") : ""}
              onChange={(e) => setTyped({ ...typed, [f.name]: e.target.value })}
            />
          </Field>
        ))}
        {!canSave && tool.fields.some((f) => f.secret) ? <p className="text-sm text-warning">The CRM has no encryption key set, so a key cannot be saved safely. Ask whoever deploys to set it.</p> : null}
        <span className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!Object.keys(sent).length || save.isPending || (hasSecretToSave && !canSave)}
            onClick={() =>
              save.mutate(
                { tool: tool.tool, data: { values: sent } },
                { onSuccess: () => { setTyped({}); setTested(null); toast.success("Saved"); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't save.")) },
              )
            }
          >
            Save
          </Button>
          <Button size="sm" variant="secondary" disabled={!tool.ready || test.isPending} onClick={() => test.mutate({ tool: tool.tool }, { onSuccess: setTested, onError: (e) => toast.error(problem(e, "Couldn't test.")) })}>
            Test connection
          </Button>
          {tool.tool === "framer" ? (
            <span className="text-xs text-fg-muted">Framer reads no numbers: nothing to dry-run.</span>
          ) : (
            <>
            {leadForms ? (
              <label className="flex items-center gap-1 text-xs text-fg-muted">
                Dry run looks back
                <select aria-label="Dry run looks back" className="rounded border border-border bg-transparent px-1 py-0.5 text-sm" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                  {[1, 7, 30].map((d) => <option key={d} value={d}>{d === 1 ? "1 day" : `${d} days`}</option>)}
                </select>
              </label>
            ) : null}
            <Button size="sm" variant="secondary" disabled={!tool.ready || dryRun.isPending} onClick={() => dryRun.mutate(leadForms ? { tool: tool.tool, params: { days } } : { tool: tool.tool }, { onSuccess: setDry, onError: (e) => toast.error(problem(e, "Couldn't run the dry run.")) })}>
            Dry run
          </Button>
            </>
          )}
          {tool.enabled ? (
            <Button size="sm" variant="secondary" title="Runs the daily sync now, for real" disabled={refreshNow.isPending} onClick={() => refreshNow.mutate({ tool: tool.tool }, { onSuccess: () => { toast.success("Refreshed"); void refresh(); }, onError: (e) => toast.error(problem(e, "Couldn't refresh.")) })}>
              {refreshNow.isPending ? "Refreshing…" : "Refresh"}
            </Button>
          ) : null}
          <Button
            size="sm"
            variant={tool.enabled ? "secondary" : "primary"}
            disabled={flip.isPending || (!tool.enabled && !tool.ready)}
            onClick={() => flip.mutate({ tool: tool.tool, data: { enabled: !tool.enabled } }, { onSuccess: () => void refresh(), onError: (e) => toast.error(problem(e, "Couldn't change the switch.")) })}
          >
            {tool.enabled ? "Turn off" : "Turn on"}
          </Button>
        </span>
        <p className="text-xs text-fg-muted">Test connection and Dry run only read from the tool and keep nothing. Keys are kept sealed and are never shown again. It reads {tool.cadence === "daily" ? "once a day" : "every Tuesday"}.</p>
        {tool.enabled ? (
          <p className="text-xs text-fg-muted">
            {leadForms ? "Refresh reads new responses now, on the live path, and works like the daily 06:00 IST run: it adds leads for real and sets the start point if there is none." : "Refresh runs what the schedule runs, now, on the live path: it writes for real."}
          </p>
        ) : null}
        {tested ? (
          tested.ok ? <p role="status" className="text-sm">{tested.message}</p>
          : /^Framer('s project did not| was connected)/.test(tested.message) ? <p role="status" className="text-sm text-amber-600">Framer's project didn't open: {tested.message}</p>
          : <p role="status" className="text-sm">Not working: {tested.message}</p>
        ) : null}
        {tested ? <TestScopeLine result={tested} /> : null}
        {dry ? (
          <p role="status" className="text-sm">
            {dry.notes?.length ? <>Dry run for {formatDay(dry.period)} (nothing was kept): {dry.notes.join(" ")}</> : <>Dry run for {formatDay(dry.period)}: nothing was kept. It would write {formatNumber(dry.written)} {dry.written === 1 ? "number" : "numbers"} ({formatNumber(dry.skipped_manual)} left alone because someone entered them).</>}
            {"aeo_engines" in dry.numbers ? ` AI answers: ${formatNumber(dry.numbers.aeo_answers_read)} answers read across ${formatNumber(dry.numbers.aeo_engines)} engines; ${formatNumber(dry.numbers.aeo_numbers_written)} engine numbers would be written, ${formatNumber(dry.numbers.aeo_skipped)} skipped.` : ""}
            {!dry.notes?.length && Object.entries(dry.numbers).some(([k]) => k.startsWith("leads_")) ? ` People: ${formatNumber(dry.numbers.leads_new)} new event leads, ${formatNumber(dry.numbers.leads_existing)} already in the CRM, ${formatNumber(dry.numbers.webinars_unmatched)} webinars with no matching event.` : ""}
          </p>
        ) : null}
        {leadForms ? (
          <p role="note" className="text-xs text-fg-muted">
            {tool.pull_since
              ? `Start point: ${formatIst(tool.pull_since)}. Only responses submitted after it are imported.`
              : "Start point: not set yet. The first real run (every day at 06:00 IST) sets it and imports nothing. Only responses submitted after the start point are ever imported; earlier ones are not (the CSV upload still takes them)."}
          </p>
        ) : null}
        {tool.last_synced_at ? (
          <p className="text-xs text-fg-muted">
            Last synced: {formatDateTime(tool.last_synced_at)}, for {formatDay(tool.last_period)}. {tool.last_status === "ok" ? "It worked." : `It failed: ${tool.last_error ?? "see the recent runs"}`}
            {tool.last_status === "ok" && tool.recent[0]?.notes?.length ? ` ${tool.recent[0].notes.join(" ")}` : ""}
            {tool.last_status === "ok" && !tool.recent[0]?.notes?.length && tool.recent[0]?.counts ? ` ${formatNumber(tool.recent[0].counts.written ?? 0)} ${tool.recent[0].counts.written === 1 ? "number" : "numbers"} written (${formatNumber(tool.recent[0].counts.skipped_manual ?? 0)} left alone because someone entered them).` : ""}
            {tool.last_status === "ok" && tool.recent[0]?.counts?.aeo_engines != null ? ` AI answers: ${formatNumber(tool.recent[0].counts.aeo_answers_read ?? 0)} answers read across ${formatNumber(tool.recent[0].counts.aeo_engines)} engines; ${formatNumber(tool.recent[0].counts.aeo_numbers_written ?? 0)} engine numbers written, ${formatNumber(tool.recent[0].counts.aeo_skipped ?? 0)} skipped.` : ""}
          </p>
        ) : tool.enabled ? (
          <p className="text-xs text-fg-muted">On, and has not run yet.</p>
        ) : null}
        {tool.tool === "brevo" && tool.ready ? <BrevoLists /> : null}
        {tool.tool === "reddit_ads" ? <RedditConnect tool={tool} /> : null}
        {tool.csv_fallback ? <p className="text-xs text-fg-muted">Without this connection: {tool.csv_fallback}</p> : null}
      </div>
    </SettingsCard>
  );
}

/** Marketing tools the CRM reads numbers from (Brevo first). Marketing admins only. Off by default; every tool is only read, never changed. */
export function ToolConnectionsCard() {
  const list = useListToolConnections();
  if (list.isPending) return <Skeleton className="h-48" />;
  if (list.isError || !list.data) return <ErrorState title="The marketing tool connections could not load" action={<Button size="sm" onClick={() => void list.refetch()}>Try again</Button>} />;
  return (
    <>
      <GoogleSyncCard />
      {list.data.items.map((t) => (
        <Tool key={t.tool} tool={t} canSave={list.data.can_save_secrets} />
      ))}
      <RecotapTierCard />
      <RecotapFeedCard />
    </>
  );
}
