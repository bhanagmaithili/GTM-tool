import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  getGetClientFactQueryKey,
  getListClientFactsQueryKey,
  useApproveClientFact,
  useChangeClientFact,
  useGetClientFact,
  useRetireClientFact,
} from "@/shared/api/generated/client-facts/client-facts";
import type { ClientFactDetail } from "@/shared/api/generated/model";
import { formatDate, formatDateTime } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, ErrorState, Field, Input, Select, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { kindLabel, STATUS, webLink } from "./facts";

/** One fact: where it stands, its source, approve or retire it, and every change with what it was. Nothing is deleted: retire it instead. */
export function FactDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const fact = useGetClientFact(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={fact.data ? `${fact.data.customer}: ${kindLabel(fact.data.kind)}` : "Fact"}>
      {fact.isLoading ? <Skeleton className="h-64" /> : fact.error || !fact.data ? <ErrorState title="Couldn't open this fact" /> : <Body fact={fact.data} />}
    </Dialog>
  );
}

function Body({ fact }: { fact: ClientFactDetail }) {
  const queryClient = useQueryClient();
  const change = useChangeClientFact();
  const approve = useApproveClientFact();
  const retire = useRetireClientFact();
  const [named, setNamed] = useState(fact.named);
  const [standsIn, setStandsIn] = useState(fact.anonymised_name ?? "");
  const [claim, setClaim] = useState(fact.claim);
  const [value, setValue] = useState(fact.value ?? "");
  const [source, setSource] = useState(fact.source_url ?? "");
  const [expires, setExpires] = useState(fact.expires_on ?? "");
  const [notes, setNotes] = useState(fact.notes ?? "");
  const { data: me } = useMe();
  const [retiring, setRetiring] = useState(false);
  const [reason, setReason] = useState("");
  const shown = STATUS[fact.status] ?? { label: fact.status, color: "gray" as const };
  const closed = fact.recorded_status === "retired";
  // The server decides; this only keeps the button away from someone it would refuse: the author (an admin may approve their own) or anyone but the named approver.
  const admin = Boolean(me?.is_admin);
  const canApprove = admin || (fact.created_by?.id !== me?.id && (!fact.approver || fact.approver.id === me?.id));

  const refresh = () => {
    for (const key of [getGetClientFactQueryKey(fact.id), getListClientFactsQueryKey()]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const run = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
      refresh();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
        <Tag color={shown.color}>{shown.label}</Tag>
        {fact.approved_by ? (
          <span>
            approved by {fact.approved_by.name}
            {fact.approved_at ? ` · ${formatDate(fact.approved_at)}` : ""}
          </span>
        ) : (
          <span>
            {fact.approver ? `${fact.approver.name} approves it` : "Someone other than its author approves it"}
            {fact.approval_step ? ` · ${fact.approval_step}` : ""}
          </span>
        )}
      </div>
      <div className="grid gap-3">
        <Field label="Show the customer's name?">
          <Select value={named ? "named" : "anonymised"} disabled={closed} onChange={(event) => setNamed(event.target.value === "named")}>
            <option value="named">Named: content may name them</option>
            <option value="anonymised">Anonymised: never named or sent</option>
          </Select>
        </Field>
        {named ? null : (
          <Field label="What stands in for the customer" hint="Sent instead of the name. Empty: &quot;a customer&quot;. It must not name them.">
            <Input maxLength={200} value={standsIn} disabled={closed} onChange={(event) => setStandsIn(event.target.value)} placeholder="a UK payroll and HR software provider" />
          </Field>
        )}
        <Field label="The fact, in words">
          <Input value={claim} disabled={closed} onChange={(event) => setClaim(event.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="The figure">
            <Input value={value} disabled={closed} onChange={(event) => setValue(event.target.value)} />
          </Field>
          <Field label="Ends on">
            <Input type="date" value={expires} disabled={closed} onChange={(event) => setExpires(event.target.value)} />
          </Field>
        </div>
        <Field label="Source (link)">
          <Input value={source} disabled={closed} onChange={(event) => setSource(event.target.value)} />
        </Field>
      </div>
      {webLink(fact.source_url) ? (
        <a className="text-sm font-medium text-fg underline underline-offset-2" href={webLink(fact.source_url) ?? undefined} target="_blank" rel="noreferrer">
          Open the source
        </a>
      ) : fact.source_url ? (
        <p className="text-sm text-danger">The source isn't a web link (it must start with http:// or https://): change it before this can be approved.</p>
      ) : null}
      <Field label="Notes">
        <Textarea rows={2} value={notes} disabled={closed} onChange={(event) => setNotes(event.target.value)} />
      </Field>
      {fact.recorded_status === "approved" ? <p className="text-sm text-fg-muted">Changing the words, figure, source, end date or whether the customer is named sends it back for a new approval.</p> : null}
      {closed ? (
        <p className="text-sm text-fg-muted">Retired facts are final. Add a new fact to replace it.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            loading={change.isPending}
            onClick={() =>
              void run(() => change.mutateAsync({ factId: fact.id, data: { named, anonymised_name: named ? "" : standsIn.trim(), claim: claim.trim(), value: value.trim() || null, source_url: source.trim() || null, expires_on: expires || null, notes: notes.trim() || null } }), "Saved")
            }
          >
            Save changes
          </Button>
          {fact.recorded_status === "draft" && canApprove ? (
            <Button loading={approve.isPending} onClick={() => void run(() => approve.mutateAsync({ factId: fact.id }), "Approved")}>
              Approve
            </Button>
          ) : null}
          <Button onClick={() => setRetiring(true)}>Retire</Button>
        </div>
      )}
      {retiring ? (
        <div className="flex flex-col gap-2 rounded-lg border border-border p-3">
          <Field label="Why is it being retired? (optional)">
            <Input value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <div className="flex gap-2">
            <Button variant="primary" loading={retire.isPending} onClick={() => void run(() => retire.mutateAsync({ factId: fact.id, data: { reason: reason.trim() || null } }), "Retired")}>
              Retire it
            </Button>
            <Button onClick={() => setRetiring(false)}>Cancel</Button>
          </div>
        </div>
      ) : null}
      <section aria-label="Change log">
        <h3 className="mb-2 text-sm font-medium">Change log</h3>
        <ol className="flex flex-col gap-2">
          {fact.events
            .slice()
            .reverse()
            .map((event) => (
              <li key={event.id} className="text-sm">
                <span className="font-medium">{event.by?.name ?? "Someone"}</span> {VERB[event.kind] ?? "changed it"}
                <span className="text-fg-muted"> · {formatDateTime(event.created_at)}</span>
                {event.body ? <p className="mt-0.5 whitespace-pre-wrap text-fg-muted">{event.body}</p> : null}
              </li>
            ))}
        </ol>
      </section>
    </div>
  );
}

const VERB: Record<string, string> = { created: "added it", changed: "changed it", approved: "approved it", reopened: "sent it back for approval", retired: "retired it" };
