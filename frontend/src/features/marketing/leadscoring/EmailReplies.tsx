import { useState } from "react";

import { ApiError } from "@/shared/api/http";
import { formatDate } from "@/shared/lib/format";
import { Button, Card, EmptyState, ErrorState, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { type EmailReply, LABELS, useBrevoToken, useMakeLead, useNotLead, useRelabel, useReplies } from "./emailRepliesApi";
import { useMeCan } from "./leadScoringApi";

const why = (e: unknown) => (e instanceof ApiError ? e.detail ?? e.message : "That did not work. Try again.");
const SOURCE = { sdr: "SDR email", ae: "AE email", mass: "Mass email", abm: "ABM email" } as const;

function Row({ r }: { r: EmailReply }) {
  const make = useMakeLead();
  const not = useNotLead();
  const relabel = useRelabel();
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const fail = (e: unknown) => toast.error(why(e));
  const by = r.labelled_by === "ai" ? "AI" : r.labelled_by === "person" ? "A person" : "Rules";
  return (
    <tr className="border-t border-line-subtle align-top">
      <td className="px-4 py-3">
        <div className="font-medium">{r.from_email}</div>
        <div className="text-xs text-fg-muted">{formatDate(r.received_at)}</div>
        <Tag color="gray">{SOURCE[r.mailbox_kind]}</Tag>
        {r.owner ? <div className="mt-1 text-xs text-fg-muted">Owner: {r.owner}</div> : null}
      </td>
      <td className="max-w-md py-3 pr-3 text-sm">
        {r.answered_subject ? <div className="text-xs text-fg-muted">Answering: {r.answered_subject}</div> : null}
        <p className="whitespace-pre-wrap">{r.body ?? r.preview ?? ""}</p>
        {r.basis ? <p className="mt-1 text-xs text-fg-muted">Label based on: “{r.basis}”</p> : null}
      </td>
      <td className="py-3 pr-3">
        <select aria-label={`Label for ${r.from_email}`} className="rounded-md border border-line bg-surface px-2 py-1 text-sm" value={r.label ?? "unclear"} disabled={relabel.isPending} onChange={(e) => relabel.mutate({ id: r.id, value: e.target.value }, { onError: fail })}>
          {LABELS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <div className="mt-1 text-xs text-fg-muted">{by}, {r.confidence ?? 0}% sure</div>
      </td>
      <td className="px-4 py-3">
        {asking ? (
          <div className="flex min-w-56 flex-col gap-1">
            <label className="flex flex-col gap-1 text-xs font-medium">Why is it not a lead?<Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
            <div className="flex gap-1">
              <Button size="sm" disabled={!reason.trim()} loading={not.isPending} onClick={() => not.mutate({ id: r.id, value: reason }, { onSuccess: () => toast.success("Marked: not a lead."), onError: fail })}>Not a lead</Button>
              <Button size="sm" variant="secondary" onClick={() => setAsking(false)}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-1">
            <Button size="sm" loading={make.isPending} onClick={() => make.mutate({ id: r.id, value: null }, { onSuccess: () => toast.success("Lead made."), onError: fail })}>Make a lead</Button>
            <Button size="sm" variant="secondary" onClick={() => setAsking(true)}>Not a lead</Button>
          </div>
        )}
      </td>
    </tr>
  );
}

function BrevoCard() {
  const token = useBrevoToken();
  return (
    <Card className="flex flex-col gap-2 p-4">
      <h2 className="text-base font-semibold">Brevo webhook (mass emails)</h2>
      <p className="text-xs text-fg-muted">Brevo reports opens, clicks, unsubscribes and bounces of mass emails. Make a secret, then add the address below to Brevo&rsquo;s marketing webhooks. A new secret stops the old one working. Opens through a privacy proxy are logged and never scored.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" loading={token.isPending} onClick={() => token.mutate(undefined, { onError: (e) => toast.error(why(e)) })}>Make a new secret</Button>
        {token.data ? <code className="break-all rounded bg-surface-muted px-2 py-1 text-xs">{`${window.location.origin}${token.data.path}?token=${token.data.token}`}</code> : null}
      </div>
      {token.data ? <p className="text-xs text-fg-muted">Copy it now: the secret is shown only here.</p> : null}
    </Card>
  );
}

/** Lead scoring > Email replies to sort: replies the rules could not place, for the owner of the email each one answered. Make a lead (their score then counts the reply) or Not a lead (a reason is required). Each owner sees their own by default; Marketing can see all.
 * A label can be changed (it undoes nothing and sends nothing) and each change is counted, so the labeller can be checked. Nothing on this page sends an email. */
export function EmailReplies() {
  const can = useMeCan().data;
  const [scope, setScope] = useState<"mine" | "all">("mine");
  const list = useReplies(scope);
  if (list.error) return <ErrorState title="Email replies could not be loaded" />;
  if (!list.data) return <Skeleton className="h-48" />;
  const d = list.data;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant={scope === "mine" ? "primary" : "secondary"} onClick={() => setScope("mine")}>Mine{d.to_sort_mine ? ` ${d.to_sort_mine}` : ""}</Button>
        {d.to_sort_all !== null ? <Button size="sm" variant={scope === "all" ? "primary" : "secondary"} onClick={() => setScope("all")}>Everyone{d.to_sort_all ? ` ${d.to_sort_all}` : ""}</Button> : null}
        <span className="ml-auto text-xs text-fg-muted">{d.labels_changed} of {d.labelled} labels changed by a person</span>
      </div>
      {!d.items.length ? <EmptyState title="No replies to sort" description="Replies the rules cannot place appear here: a question, a maybe, or a wrong person." /> : (
        <Card>
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-fg-muted"><th className="px-4 py-2">From</th><th>Reply</th><th>Label</th><th className="px-4">Decide</th></tr></thead>
            <tbody>{d.items.map((r) => <Row key={r.id} r={r} />)}</tbody>
          </table>
          <p className="border-t border-line-subtle px-4 py-2.5 text-xs text-fg-muted">Only replies to emails the CRM sent, or about a person it knows, are kept. The quoted earlier email and the signature are cut off.</p>
        </Card>
      )}
      {can?.rules ? <BrevoCard /> : null}
    </div>
  );
}
