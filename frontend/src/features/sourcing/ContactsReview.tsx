import { useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Plus, RefreshCw } from "lucide-react";
import { useState } from "react";

import { addBacklogContact, findBacklogContacts, getGetBacklogContactsQueryKey, reviewBacklogContact, useGetBacklogContacts } from "@/shared/api/generated/sourcing/sourcing";
import type { AccountContacts, BacklogContact, ContactReviewBuyingRole } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Badge, Button, Field, Input, Select, Skeleton, Tag, Tooltip, toast } from "@/shared/ui";
import { useRefreshSourcing } from "./useRefreshSourcing";

type Role = NonNullable<ContactReviewBuyingRole>;
const ROLES: { value: Role; label: string }[] = [
  { value: "economic_buyer", label: "Economic buyer" },
  { value: "champion", label: "Champion" },
  { value: "second_budget", label: "Second budget" },
  { value: "signer", label: "Signer" },
  { value: "adjacent", label: "Adjacent" },
];
const FIELD_LABEL: Record<string, string> = { first_name: "First name", last_name: "Last name", title: "Title", seniority: "Seniority", email: "Email", phone: "Phone", linkedin_url: "LinkedIn", timezone: "Time zone", buying_role: "Buying role" };

function ContactRow({ contact, busy, onReview }: { contact: BacklogContact; busy: boolean; onReview: (body: { decision?: "approve" | "reject"; buying_role?: Role; reason?: string | null }) => void }) {
  const waiting = contact.prospect_status === "pending_review";
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-medium break-words text-fg">{contact.name}</span>
        {contact.title ? <span className="text-fg-muted">{contact.title}</span> : null}
        {contact.prospect_status === "ready" ? <Badge tone="success">Ready</Badge> : null}
        {waiting ? <Badge tone="warning">To review</Badge> : null}
        {contact.prospect_status === "rejected" ? <Badge tone="neutral">Rejected</Badge> : null}
        {contact.do_not_contact ? <Badge tone="danger">Do not contact</Badge> : null}
        {contact.conflicts.length ? (
          <Tooltip content={contact.conflicts.map((item) => `${FIELD_LABEL[item.field] ?? item.field}: kept "${item.ours ?? ""}", Studio found "${item.studio ?? ""}"`).join(". ")}>
            <span>
              <Tag color="amber">Check</Tag>
            </span>
          </Tooltip>
        ) : null}
      </div>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
        {contact.email ? <span className="break-all">{contact.email}</span> : <span>No email</span>}
        {contact.email_grade ? <Tag>Grade {contact.email_grade}</Tag> : null}
        {contact.email && !contact.email_sendable ? <Tag color="red">{contact.email_status === "bounced" ? "Bounced" : contact.email_status === "elsewhere" ? "Email at another company" : "Do not send"}</Tag> : null}
        {contact.phone ? <span>{contact.phone}</span> : null}
        {contact.linkedin_url ? (
          <a href={contact.linkedin_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-0.5 text-accent hover:underline">
            LinkedIn <ExternalLink aria-hidden className="size-3" />
          </a>
        ) : null}
      </p>
      {contact.why_this_person ? (
        <p className="text-xs break-words text-fg">
          {contact.why_this_person}
          {contact.evidence_url ? (
            <>
              {" "}
              <a href={contact.evidence_url} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                Evidence
              </a>
            </>
          ) : null}
        </p>
      ) : null}
      {contact.do_not_contact ? null : (
        <div className="flex flex-wrap items-center gap-2">
          <Select aria-label={`Buying role for ${contact.name}`} value={contact.buying_role ?? ""} disabled={busy} onChange={(event) => onReview({ buying_role: event.target.value as Role })} className="h-8 w-48 sm:w-40">
            <option value="" disabled>
              Buying role
            </option>
            {ROLES.map((role) => (
              <option key={role.value} value={role.value}>
                {role.label}
              </option>
            ))}
          </Select>
          {contact.prospect_status !== "ready" ? (
            <Button size="sm" data-tour="contact-approve" variant={waiting ? "primary" : undefined} disabled={busy} onClick={() => onReview({ decision: "approve" })}>
              Approve
            </Button>
          ) : null}
          {contact.prospect_status !== "rejected" && !rejecting ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRejecting(true)}>
              Reject
            </Button>
          ) : null}
        </div>
      )}
      {rejecting ? (
        <div className="flex flex-wrap items-center gap-2">
          <Input aria-label={`Why reject ${contact.name}`} placeholder="Why, if you want to say (optional)" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} className="h-8 min-w-0 flex-1 basis-56" />
          <Button size="sm" disabled={busy} onClick={() => (onReview({ decision: "reject", reason: reason.trim() || null }), setRejecting(false))}>
            Reject
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRejecting(false)}>
            Cancel
          </Button>
        </div>
      ) : null}
    </li>
  );
}

function status(data: AccountContacts) {
  if (data.state === "finding") return <Badge tone="info">Finding contacts</Badge>;
  if (data.state === "failed") return <Badge tone="danger">Didn't finish</Badge>;
  if (data.thin) return <Badge tone="warning">Thin</Badge>;
  if (data.state === "done") return <Badge tone="success">Ready for a rep</Badge>;
  return null;
}

/** Who prospecting found for this account, with what Annie needs to decide (spec 20.6). */
export function ContactsReview({ accountId }: { accountId: string }) {
  const queryClient = useQueryClient();
  const refresh = useRefreshSourcing();
  const query = useGetBacklogContacts(accountId, { query: { refetchInterval: 30_000 } });
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState("");
  const [adding, setAdding] = useState(false);
  if (query.isLoading) return <Skeleton className="mb-4 h-24" />;
  if (!query.data) return null;
  const data = query.data;
  const saved = (next: AccountContacts) => {
    queryClient.setQueryData(getGetBacklogContactsQueryKey(accountId), next);
    refresh();
  };
  const act = async (work: () => Promise<void>, fallback: string) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : fallback);
    } finally {
      setBusy(false);
    }
  };
  const add = () =>
    void act(async () => {
      saved(await addBacklogContact(accountId, { linkedin_url: url.trim() }));
      setUrl("");
      setAdding(false);
      toast.success("Added. Studio's filling in the rest.");
    }, "Couldn't add them");
  return (
    <section aria-label="Contacts" className="-mx-5 mb-4 border-b border-line" data-tour="contacts-review">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pb-3">
        <div className="min-w-0">
          <h3 className="flex flex-wrap items-center gap-2 text-sm font-medium text-fg">
            Contacts {status(data)}
          </h3>
          <p className="mt-0.5 text-xs text-fg-muted">
            {data.ready} ready{data.pending ? `, ${data.pending} to review` : ""}
            {data.thin && data.missing.length ? `. Needs ${data.missing.join(", ")}.` : ""}
            {data.state === "waiting" ? ". Prospecting hasn't run on this account yet." : ""}
          </p>
          {data.error ? <p className="mt-0.5 text-xs break-words text-danger">{data.error}</p> : null}
          {data.notes ? <p className="mt-0.5 text-xs break-words text-fg-muted">{data.notes}</p> : null}
        </div>
        <div className="flex flex-wrap gap-1">
          <Button size="sm" data-tour="contact-add" onClick={() => setAdding((open) => !open)}>
            <Plus aria-hidden className="size-3.5" /> Add contact
          </Button>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy || data.state === "finding"}
            onClick={() =>
              void act(async () => {
                toast.success((await findBacklogContacts(accountId)).detail);
                await query.refetch();
                refresh();
              }, "Couldn't start that")
            }
          >
            <RefreshCw aria-hidden className="size-3.5" /> {data.prospected_at ? "Check again" : "Find contacts"}
          </Button>
        </div>
      </div>
      {adding ? (
        <div className="flex flex-wrap items-end gap-2 px-5 pb-3">
          <Field label="LinkedIn profile" className="min-w-0 flex-1 basis-64">
            <Input value={url} placeholder="https://www.linkedin.com/in/…" onChange={(event) => setUrl(event.target.value)} />
          </Field>
          <Button size="sm" variant="primary" disabled={busy || !url.trim()} onClick={add}>
            Add
          </Button>
        </div>
      ) : null}
      {data.contacts.length ? (
        <ul className="divide-y divide-line-subtle border-t border-line-subtle">
          {data.contacts.map((contact) => (
            <ContactRow key={contact.id} contact={contact} busy={busy} onReview={(body) => void act(async () => saved(await reviewBacklogContact(accountId, contact.id, body)), "Couldn't change that")} />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
