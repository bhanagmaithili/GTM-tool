import { useState } from "react";

import { formatDate, formatDateTime } from "@/shared/lib/format";
import { Button, Dialog, ErrorState, Field, Input, Skeleton, Tag, Textarea, toast } from "@/shared/ui";
import { type ClaimDetail as Detail, useClaim, useClaimActions } from "./claimsApi";
import { STATUS, VERB, webLink } from "./claims";

/** One competitor claim: where it stands, its source and end date, approve or retire it, and every change with what it was. Nothing is deleted: retire it instead. */
export function ClaimDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const claim = useClaim(id);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} side="right" title={claim.data ? `${claim.data.competitor}: claim` : "Claim"}>
      {claim.isLoading ? <Skeleton className="h-64" /> : claim.error || !claim.data ? <ErrorState title="Couldn't open this claim" /> : <Body claim={claim.data} />}
    </Dialog>
  );
}

function Body({ claim }: { claim: Detail }) {
  const { change, approve, retire } = useClaimActions();
  const [competitor, setCompetitor] = useState(claim.competitor);
  const [words, setWords] = useState(claim.claim);
  const [source, setSource] = useState(claim.source_url ?? "");
  const [evidence, setEvidence] = useState(claim.evidence ?? "");
  const [expires, setExpires] = useState(claim.expires_on);
  const [retiring, setRetiring] = useState(false);
  const [reason, setReason] = useState("");
  const shown = STATUS[claim.status] ?? { label: claim.status, color: "gray" as const };
  const closed = claim.recorded_status === "retired";
  const run = async (work: () => Promise<unknown>, done: string) => {
    try {
      await work();
      toast.success(done);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That wasn't saved");
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
        <Tag color={shown.color}>{shown.label}</Tag>
        {claim.approved_by ? (
          <span>
            approved by {claim.approved_by.name}
            {claim.approved_at ? ` · ${formatDate(claim.approved_at)}` : ""}
          </span>
        ) : (
          <span>The product reviewer or an admin approves it</span>
        )}
      </div>
      <div className="grid gap-3">
        <Field label="Competitor">
          <Input value={competitor} disabled={closed} onChange={(event) => setCompetitor(event.target.value)} />
        </Field>
        <Field label="The claim, as it may be printed">
          <Input maxLength={500} value={words} disabled={closed} onChange={(event) => setWords(event.target.value)} />
        </Field>
        <Field label="Source (link)">
          <Input value={source} disabled={closed} onChange={(event) => setSource(event.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Seen on">
            <Input type="date" value={claim.seen_on} disabled readOnly />
          </Field>
          <Field label="Ends on">
            <Input type="date" value={expires} disabled={closed} onChange={(event) => setExpires(event.target.value)} />
          </Field>
        </div>
        <Field label="What the page showed">
          <Textarea rows={2} value={evidence} disabled={closed} onChange={(event) => setEvidence(event.target.value)} />
        </Field>
      </div>
      {webLink(claim.source_url) ? (
        <a className="text-sm font-medium text-fg underline underline-offset-2" href={webLink(claim.source_url) ?? undefined} target="_blank" rel="noreferrer">
          Open the source
        </a>
      ) : claim.source_url ? (
        <p className="text-sm text-danger">The source isn't a web link (it must start with http:// or https://): change it before this can be approved.</p>
      ) : null}
      {claim.recorded_status === "approved" ? <p className="text-sm text-fg-muted">Changing the competitor, wording, source or end date sends it back for a new approval.</p> : null}
      {closed ? (
        <p className="text-sm text-fg-muted">Retired claims are final. Add a new claim to replace it.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            loading={change.isPending}
            onClick={() => void run(() => change.mutateAsync({ id: claim.id, data: { competitor: competitor.trim(), claim: words.trim(), source_url: source.trim() || null, evidence: evidence.trim() || null, expires_on: expires || null } }), "Saved")}
          >
            Save changes
          </Button>
          {claim.recorded_status === "draft" && claim.can_approve ? (
            <Button loading={approve.isPending} onClick={() => void run(() => approve.mutateAsync(claim.id), "Approved")}>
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
            <Button variant="primary" loading={retire.isPending} onClick={() => void run(() => retire.mutateAsync({ id: claim.id, reason: reason.trim() || null }), "Retired")}>
              Retire it
            </Button>
            <Button onClick={() => setRetiring(false)}>Cancel</Button>
          </div>
        </div>
      ) : null}
      <section aria-label="Change log">
        <h3 className="mb-2 text-sm font-medium">Change log</h3>
        <ol className="flex flex-col gap-2">
          {claim.events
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
