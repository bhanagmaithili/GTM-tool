import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getFiresideSignupsQueryKey, useFiresideChampions, useFiresideSignups, useSetSignupForm } from "@/shared/api/generated/events/events";
import type { FiresideAccount } from "@/shared/api/generated/model";
import { useCan } from "@/shared/session/me";
import { Badge, Button, ErrorState, Input, Skeleton } from "@/shared/ui";

const PERMISSION = "permission granted";

function AccountRow({ row }: { row: FiresideAccount }) {
  return (
    <li className="flex flex-col gap-1 rounded-md border p-3" data-testid="fireside-account">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{row.account}</span>
        {row.why.map((w) => <Badge key={w}>{w}</Badge>)}
        {row.permission_expires_on ? <span className="text-xs text-muted-foreground">permission ends {row.permission_expires_on}</span> : null}
      </div>
      {row.champions.length === 0 ? (
        <span className="text-sm text-muted-foreground">No champion marked yet</span>
      ) : (
        <ul className="text-sm">{row.champions.map((c) => <li key={c.contact_id}>{c.name}{c.title ? `, ${c.title}` : ""}</li>)}</ul>
      )}
    </li>
  );
}

function Champions({ eventId }: { eventId: string }) {
  const { data, isLoading, isError } = useFiresideChampions(eventId);
  if (isLoading) return <Skeleton className="h-24" />;
  if (isError || !data) return <ErrorState title="Couldn't load the champions list" />;
  const permitted = data.accounts.filter((a) => a.why.some((w) => w.toLowerCase().endsWith(PERMISSION)));
  const tierOne = data.accounts.filter((a) => !permitted.includes(a));
  const withNone = data.accounts.every((a) => a.champions.length === 0);
  const list = (title: string, rows: FiresideAccount[], id: string) => (
    <section data-testid={id} className="flex min-w-0 flex-1 flex-col gap-2">
      <h4 className="text-sm font-medium">{title} ({rows.length})</h4>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">None.</p> : <ul className="flex flex-col gap-2">{rows.map((r) => <AccountRow key={r.account_id} row={r} />)}</ul>}
    </section>
  );
  return (
    <div className="flex flex-col gap-2">
      {withNone ? <p className="text-sm text-muted-foreground" data-testid="fireside-no-champions">No champions marked yet.</p> : null}
      <div className="flex flex-col gap-4 md:flex-row">
        {list("Customers who allowed it", permitted, "fireside-permitted")}
        {list("Tier 1 accounts", tierOne, "fireside-tier1")}
      </div>
      <p className="text-xs text-muted-foreground">{data.note}</p>
    </div>
  );
}

function FormPicker({ eventId, current }: { eventId: string; current: string | null | undefined }) {
  const queryClient = useQueryClient();
  const [key, setKey] = useState(current ?? "");
  const save = useSetSignupForm({ mutation: { onSuccess: () => queryClient.invalidateQueries({ queryKey: getFiresideSignupsQueryKey(eventId) }) } });
  return (
    <div className="flex flex-wrap items-end gap-2" data-testid="fireside-form-picker">
      <label className="flex flex-col gap-1 text-sm">Sign-up form key
        <Input value={key} onChange={(e) => setKey(e.target.value)} placeholder="From Settings, Website forms" />
      </label>
      <Button type="button" disabled={save.isPending} onClick={() => save.mutate({ eventId, data: { form_key: key.trim() || null } })}>Save form</Button>
    </div>
  );
}

function Signups({ eventId }: { eventId: string }) {
  const canEvents = useCan("manage_events");
  const canSourcing = useCan("manage_sourcing");
  const mayEdit = canEvents || canSourcing;
  const { data, isLoading, isError } = useFiresideSignups(eventId);
  if (isLoading) return <Skeleton className="h-24" />;
  if (isError || !data) return <ErrorState title="Couldn't load the sign-ups" />;
  return (
    <div className="flex flex-col gap-2">
      <h4 className="text-sm font-medium">Sign-ups ({data.signups.length})</h4>
      {mayEdit ? <FormPicker key={data.form_key ?? ""} eventId={eventId} current={data.form_key} /> : <p className="text-xs text-muted-foreground">{data.form_key ? `Form: ${data.form_key}` : "No sign-up form chosen yet."}</p>}
      {data.signups.length === 0 ? (
        <p className="text-sm text-muted-foreground" data-testid="fireside-no-signups">No sign-ups yet.</p>
      ) : (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-muted-foreground"><th>Name</th><th>Company</th><th>Title</th><th>Email</th><th>When</th></tr></thead>
          <tbody>{data.signups.map((s) => <tr key={s.id} data-testid="fireside-signup"><td>{s.name ?? ""}</td><td>{s.company ?? ""}</td><td>{s.title ?? ""}</td><td>{s.email ?? ""}</td><td>{s.created_at.slice(0, 10)}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}

/** A fireside chat's page: who to invite (customers who allowed it, Tier 1 accounts, their champions) and who signed up through the event's form. Read only: nothing here sends an invite. */
export function FiresideTab({ eventId }: { eventId: string }) {
  return (
    <div className="flex flex-col gap-6">
      <Champions eventId={eventId} />
      <Signups eventId={eventId} />
    </div>
  );
}
