import { useQueryClient } from "@tanstack/react-query";
import { Flame } from "lucide-react";
import { useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";

import { resolveIntentAlert, useGetDealIntentAlert } from "@/shared/api/generated/intent/intent";
import type { AlertView } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Dialog, ErrorState, Skeleton, Tag, Tooltip, toast } from "@/shared/ui";

const DEALS = /^\/api\/v2\/(deals|intent)/;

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

function useResolve(onDone: () => void) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const resolve = async (alertId: string) => {
    setBusy(true);
    try {
      await resolveIntentAlert(alertId, {});
      void queryClient.invalidateQueries({ predicate: (query) => typeof query.queryKey[0] === "string" && DEALS.test(query.queryKey[0]) });
      toast.success("Marked as dealt with");
      onDone();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "Couldn't update the alert");
    } finally {
      setBusy(false);
    }
  };
  return { busy, resolve };
}

function DealAlertDialog({ dealId, onClose }: { dealId: string; onClose: () => void }) {
  const query = useGetDealIntentAlert(dealId);
  const { busy, resolve } = useResolve(onClose);
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={query.data?.title ?? "High intent"}
      description={query.data?.deal_name ?? undefined}
      footer={
        <>
          <Button onClick={onClose}>Close</Button>
          {query.data ? (
            <Button variant="primary" disabled={busy} onClick={() => query.data && void resolve(query.data.id)}>
              Mark as dealt with
            </Button>
          ) : null}
        </>
      }
    >
      {query.isLoading ? <Skeleton className="h-40" /> : null}
      {query.error ? <ErrorState title="This alert didn't load" description="It may already have been dealt with." /> : null}
      {query.data ? <AlertDetails alert={query.data} /> : null}
    </Dialog>
  );
}

/** Shows on a deal with an open alert: the title on hover, the alert on click. */
export function HighIntentBadge({ dealId, title }: { dealId: string; title?: string | null }) {
  const [open, setOpen] = useState(false);
  const click = (event: MouseEvent) => {
    event.stopPropagation();
    setOpen(true);
  };
  return (
    <>
      <Tooltip content={title || "High intent"}>
        <button type="button" onClick={click} aria-label={`High intent: ${title || "see the alert"}`} className="inline-flex items-center rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <Tag color="red">
            <Flame aria-hidden className="size-3" /> High intent
          </Tag>
        </button>
      </Tooltip>
      {open ? <DealAlertDialog dealId={dealId} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

/** The alert list for a person's home: what's hot on the deals they own. */
export function MyHighIntent({ alerts: all }: { alerts: AlertView[] }) {
  const [onlySilent, setOnlySilent] = useState(false);
  const anySilent = all.some((alert) => alert.silent);
  const alerts = onlySilent ? all.filter((alert) => alert.silent) : all;
  const [open, setOpen] = useState<AlertView | null>(null);
  const { busy, resolve } = useResolve(() => setOpen(null));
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
      <Dialog
        open={open !== null}
        onOpenChange={(next) => !next && setOpen(null)}
        title={open?.title ?? ""}
        description={open?.deal_name ?? undefined}
        footer={
          <>
            <Button onClick={() => setOpen(null)}>Close</Button>
            <Button variant="primary" disabled={busy} onClick={() => open && void resolve(open.id)}>
              Mark as dealt with
            </Button>
          </>
        }
      >
        {open ? <AlertDetails alert={open} /> : null}
      </Dialog>
    </>
  );
}
