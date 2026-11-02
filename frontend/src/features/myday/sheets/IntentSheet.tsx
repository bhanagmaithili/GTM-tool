import { useState } from "react";
import { Link } from "react-router-dom";

import { AlertDetails } from "@/features/intent/HighIntent";
import { useAlertActions } from "@/features/intent/useAlertActions";
import type { AlertView } from "@/shared/api/generated/model";
import { Button, Dialog } from "@/shared/ui";

function OneAlert({ alert, list, canAct, onGone }: { alert: AlertView; list: boolean; canAct: boolean; onGone: () => void }) {
  const { busy, resolve, snooze } = useAlertActions(onGone);
  return (
    <article className="flex flex-col gap-3">
      {list ? (
        <h3 className="text-sm font-medium text-fg">
          {[alert.deal_name, alert.title].filter(Boolean).join(" · ")}
        </h3>
      ) : null}
      <AlertDetails alert={alert} />
      <div className="flex flex-wrap gap-2">
        {canAct ? (
          <>
            <Button size="sm" disabled={busy} onClick={() => void resolve(alert.id)}>
              Resolve
            </Button>
            <Button size="sm" disabled={busy} onClick={() => void snooze(alert.id)}>
              Snooze 1 week
            </Button>
          </>
        ) : null}
        {alert.deal_id ? (
          <Button asChild size="sm" variant="ghost">
            <Link to={`/deals/${alert.deal_id}?tab=cycle`}>Open deal</Link>
          </Button>
        ) : null}
      </div>
    </article>
  );
}

/** The evidence behind an intent alert, or behind a group of them. */
export function IntentSheet({ alerts, canAct, onClose }: { alerts: AlertView[]; canAct: boolean; onClose: () => void }) {
  const [gone, setGone] = useState<Set<string>>(new Set());
  const left = alerts.filter((alert) => !gone.has(alert.id));
  const list = alerts.length > 1;
  const first = alerts[0];
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      side="right"
      title={list ? `${left.length} buying signals` : first.title}
      description={list ? undefined : (first.deal_name ?? undefined)}
    >
      {alerts.some((alert) => alert.silent) ? <p className="mb-4 text-xs text-fg-muted">Nobody was emailed about {list ? "these" : "this"}: intent alerts are in silent mode, so they only show here.</p> : null}
      <div className="flex flex-col gap-6 divide-y divide-line-subtle [&>*:not(:first-child)]:pt-6">
        {left.map((alert) => (
          <OneAlert
            key={alert.id}
            alert={alert}
            list={list}
            canAct={canAct}
            onGone={() => {
              if (list) setGone((current) => new Set(current).add(alert.id));
              else onClose();
            }}
          />
        ))}
        {left.length ? null : <p className="text-sm text-fg-muted">All dealt with.</p>}
      </div>
    </Dialog>
  );
}
