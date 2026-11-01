import { useQueryClient } from "@tanstack/react-query";
import { useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";

import { resolveIntentAlert, snoozeIntentAlert, useGetDealIntentAlert } from "@/shared/api/generated/intent/intent";
import type { AlertView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Button, Dialog, ErrorState, Skeleton, Tag, Tooltip, toast } from "@/shared/ui";

const DEALS = /^\/api\/v2\/(deals|intent)/;
const WEEK = 7 * 86_400_000;
// Green for an opening, red for something at risk.
const TONE: Record<string, string> = { buying_signal: "bg-success", deal_acceleration: "bg-success", deal_risk: "bg-danger", champion_moved: "bg-danger" };

/** The whole alert: why now, what's known, who to reach, what to do next. */
export function AlertDetails({ alert }: { alert: AlertView }) {
  const facts: [string, string | null][] = [
    ["Deal", alert.deal_status],
    ["Why now", alert.why_now],
    ["Past context", alert.past_context],
    ["Next step", alert.suggested_next_step],
  ];
  return (
    <div className="flex flex-col gap-3 text-sm">
      {alert.intent_score !== null ? (
        <p className="text-xs text-fg-muted tabular-nums">
          Intent {alert.intent_score}/10{alert.trend ? ` (${alert.trend})` : ""}
        </p>
      ) : null}
      {facts.map(([label, value]) =>
        value ? (
          <div key={label} className="min-w-0">
            <p className="text-xs text-fg-muted">{label}</p>
            <p className="break-words text-fg">{value}</p>
          </div>
        ) : null,
      )}
      {alert.contacts.length ? (
        <div>
          <p className="text-xs text-fg-muted">Who to contact</p>
          <ul className="flex flex-col gap-1">
            {alert.contacts.slice(0, 3).map((person) => (
              <li key={person.name} className="min-w-0 break-words">
                <span className="font-medium text-fg">{person.name}</span>
                {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                {person.phone ? <span className="text-fg-muted"> · {person.phone}</span> : null}
                {person.email ? (
                  <>
                    {" · "}
                    <a href={`mailto:${person.email}`} className="text-accent hover:underline">
                      {person.email}
                    </a>
                  </>
                ) : null}
                {person.linkedin_url?.startsWith("http") ? (
                  <>
                    {" · "}
                    <a href={person.linkedin_url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                      LinkedIn
                    </a>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {alert.evidence.length ? (
        <div>
          <p className="text-xs text-fg-muted">Evidence</p>
          <ul className="flex flex-col gap-0.5">
            {alert.evidence.map((link) => (
              <li key={link.url} className="min-w-0 truncate">
                <a href={link.url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                  {link.label || link.url.replace(/^https?:\/\/(www\.)?/, "")}
                </a>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function useAlertActions(onDone: () => void) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const act = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      void queryClient.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && DEALS.test(query.queryKey[0]) });
      toast.success(done);
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't update the alert");
    } finally {
      setBusy(false);
    }
  };
  return {
    busy,
    resolve: (alertId: string) => act(() => resolveIntentAlert(alertId, {}), "Marked as dealt with"),
    snooze: (alertId: string) => act(() => snoozeIntentAlert(alertId, { until: new Date(Date.now() + WEEK).toISOString().slice(0, 10) }), "Snoozed for a week"),
  };
}

function AlertFooter({ alert, onClose }: { alert: AlertView | null | undefined; onClose: () => void }) {
  const { busy, resolve, snooze } = useAlertActions(onClose);
  return (
    <>
      <Button onClick={onClose}>Close</Button>
      {alert ? (
        <>
          <Button disabled={busy} onClick={() => void snooze(alert.id)}>
            Snooze a week
          </Button>
          <Button variant="primary" disabled={busy} onClick={() => void resolve(alert.id)}>
            Mark as dealt with
          </Button>
        </>
      ) : null}
    </>
  );
}

function DealAlertDialog({ dealId, onClose }: { dealId: string; onClose: () => void }) {
  const query = useGetDealIntentAlert(dealId);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={query.data?.title ?? "High intent"} description={query.data?.deal_name ?? undefined} footer={<AlertFooter alert={query.data} onClose={onClose} />}>
      {query.isLoading ? <Skeleton className="h-40" /> : null}
      {query.error ? <ErrorState title="This alert didn't load" description="It may already have been dealt with." /> : null}
      {query.data ? <AlertDetails alert={query.data} /> : null}
    </Dialog>
  );
}

interface BlinkerProps {
  dealId: string;
  title?: string | null;
  kind?: string | null;
  /** Off for an alert that isn't news, which only the deal's own page shows. */
  blinking?: boolean;
  withTitle?: boolean;
}

/** Something new happened on this deal: what it was on hover, the alert on click. */
export function Blinker({ dealId, title, kind, blinking = true, withTitle = false }: BlinkerProps) {
  const [open, setOpen] = useState(false);
  const color = (kind && TONE[kind]) || "bg-accent";
  const click = (event: MouseEvent) => {
    event.stopPropagation();
    setOpen(true);
  };
  return (
    <>
      <Tooltip content={title || "High intent"}>
        <button type="button" onClick={click} aria-label={`High intent: ${title || "see the alert"}`} className="-m-2 inline-flex min-w-0 items-center gap-1.5 rounded-sm p-2 text-xs text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <span aria-hidden className="relative inline-flex size-2.5 shrink-0">
            {blinking ? <span data-testid="blink" className={cn("absolute inline-flex size-full rounded-full opacity-70 motion-safe:animate-ping", color)} /> : null}
            <span className={cn("relative inline-flex size-2.5 rounded-full", color)} />
          </span>
          {withTitle ? <span className="max-w-72 truncate">{title || "High intent"}</span> : null}
        </button>
      </Tooltip>
      {/* The dialog's clicks stay out of the card or row it opened from. */}
      {open ? (
        <span onClick={(event) => event.stopPropagation()}>
          <DealAlertDialog dealId={dealId} onClose={() => setOpen(false)} />
        </span>
      ) : null}
    </>
  );
}

/** The alert list for a person's home: what's hot on the deals they own. */
export function MyHighIntent({ alerts: all }: { alerts: AlertView[] }) {
  const [onlySilent, setOnlySilent] = useState(false);
  const anySilent = all.some((alert) => alert.silent);
  const alerts = onlySilent ? all.filter((alert) => alert.silent) : all;
  const [open, setOpen] = useState<AlertView | null>(null);
  return (
    <>
      {anySilent ? (
        <label className="mb-2 flex items-center gap-2 text-xs text-fg-muted" data-tour="intent-silent-filter">
          <input type="checkbox" checked={onlySilent} onChange={(event) => setOnlySilent(event.target.checked)} />
          Silent alerts only
        </label>
      ) : null}
      <ul className="flex flex-col divide-y divide-line-subtle rounded-lg border border-line">
        {alerts.map((alert, index) => (
          <li key={alert.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2 text-sm">
            <button type="button" data-tour={`intent-alert-${index}`} className="min-w-0 flex-1 basis-56 text-left" onClick={() => setOpen(alert)}>
              <span className="flex items-center gap-2 font-medium text-fg">
                <span className="truncate">{alert.title}</span>
                {alert.silent ? <Tag>Silent</Tag> : null}
              </span>
              <span className="block truncate text-xs text-fg-muted">
                {alert.deal_name}
                {alert.why_now ? ` · ${alert.why_now}` : ""}
              </span>
            </button>
            {alert.deal_id ? (
              <Link to={`/deals/${alert.deal_id}`} className="text-xs text-accent hover:underline">
                Open deal
              </Link>
            ) : null}
          </li>
        ))}
      </ul>
      <Dialog open={open !== null} onOpenChange={(next) => !next && setOpen(null)} title={open?.title ?? ""} description={open?.deal_name ?? undefined} footer={<AlertFooter alert={open} onClose={() => setOpen(null)} />}>
        {open ? <AlertDetails alert={open} /> : null}
      </Dialog>
    </>
  );
}
