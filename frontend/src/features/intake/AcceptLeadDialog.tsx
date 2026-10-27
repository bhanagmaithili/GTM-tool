import { useState } from "react";
import { Link } from "react-router-dom";

import { decideInboundLead } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { addLeadWithNewAccount } from "@/shared/api/legacyMarketing";
import { createProspect } from "@/shared/api/legacyProspects";
import { Button, Dialog, Field, Input, toast } from "@/shared/ui";
import { acceptPath, leadName } from "./leads";

const EXPLAIN = {
  existing: "This person is already a prospect, so accepting would make a second one. Mark it a duplicate instead.",
  marketing_account: "Adds them to this Marketing Inbound account as a prospect, filed under the lead's channel.",
  sales_account: "Adds them to this sales account as a prospect with its owners. Marketing never takes over a sales account, so the channel stays on the inbox lead.",
  new: "Creates the company as a Marketing Inbound account and adds them to it. Its research starts as for any account added by hand, which can use Apollo and Hunter credits.",
} as const;

/** Accept a lead through the same checks as adding a prospect by hand, then record it in the inbox. */
export function AcceptLeadDialog({ lead, admin, onClose, onDone }: { lead: InboundLead; admin: boolean; onClose: () => void; onDone: () => void }) {
  const path = acceptPath(lead);
  const [draft, setDraft] = useState({
    first_name: lead.first_name ?? "",
    last_name: lead.last_name ?? "",
    email: lead.email ?? "",
    phone: lead.phone ?? "",
    title: lead.title ?? "",
    company: lead.company_name ?? "",
    website: lead.domain ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const patch = (change: Partial<typeof draft>) => setDraft((current) => ({ ...current, ...change }));
  const needsAdmin = path === "marketing_account" || path === "new";
  const person = {
    first_name: draft.first_name.trim(),
    last_name: draft.last_name.trim(),
    email: draft.email.trim() || null,
    phone: draft.phone.trim() || null,
    title: draft.title.trim() || null,
  };
  const channel = lead.channel ?? "other:Website";

  const run = async (status: "accepted" | "duplicate") => {
    setBusy(true);
    setError(null);
    try {
      if (status === "duplicate") {
        await decideInboundLead(lead.id, { status, reason: "Already a prospect", prospect_id: lead.prospect?.id ?? null });
      } else if (path === "new") {
        const created = (await addLeadWithNewAccount({ ...person, account_name: draft.company.trim(), website: draft.website.trim(), marketing_channel: channel })) as {
          id: string;
          company_id?: string;
        };
        await decideInboundLead(lead.id, { status, prospect_id: created.id, account_id: created.company_id ?? null });
      } else if (lead.account) {
        const created = await createProspect({ ...person, company_id: lead.account.id, marketing_channel: channel }, path === "marketing_account" ? "marketing" : undefined);
        await decideInboundLead(lead.id, { status, prospect_id: created.id, account_id: lead.account.id });
      }
      toast.success(status === "duplicate" ? "Marked as a duplicate" : `${leadName(lead)} is now a prospect`);
      onDone();
    } catch (problem) {
      setError(isApiError(problem) ? problem.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const blocked = needsAdmin && !admin;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={path === "existing" ? `${leadName(lead)} is already a prospect` : `Accept ${leadName(lead)}`}
      description={EXPLAIN[path]}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          {path === "existing" ? (
            <Button variant="primary" disabled={busy} onClick={() => void run("duplicate")}>
              Mark as a duplicate
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={busy || blocked || !person.first_name || (path === "new" && !(draft.company.trim() && draft.website.trim()))}
              onClick={() => void run("accepted")}
            >
              {busy ? "Adding…" : path === "new" ? "Create the account and add" : `Add to ${lead.account?.name ?? "the account"}`}
            </Button>
          )}
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {error ? <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p> : null}
        {blocked ? (
          <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">Only admins can add leads to marketing accounts, so an admin needs to accept this one.</p>
        ) : null}
        {path === "existing" && lead.prospect ? (
          <Link to={`/prospects/${lead.prospect.id}`} className="text-sm text-fg underline underline-offset-2">
            Open {lead.prospect.name}
          </Link>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="First name">
                <Input value={draft.first_name} onChange={(event) => patch({ first_name: event.target.value })} />
              </Field>
              <Field label="Last name">
                <Input value={draft.last_name} onChange={(event) => patch({ last_name: event.target.value })} />
              </Field>
              <Field label="Email">
                <Input value={draft.email} onChange={(event) => patch({ email: event.target.value })} />
              </Field>
              <Field label="Title">
                <Input value={draft.title} onChange={(event) => patch({ title: event.target.value })} />
              </Field>
            </div>
            {path === "new" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Company">
                  <Input value={draft.company} onChange={(event) => patch({ company: event.target.value })} />
                </Field>
                <Field label="Website" hint="Needed to create the account.">
                  <Input value={draft.website} onChange={(event) => patch({ website: event.target.value })} placeholder="acme.com" />
                </Field>
              </div>
            ) : null}
            <p className="text-xs text-fg-muted">Channel: {lead.channel_label ?? "Other · Website"}</p>
          </>
        )}
      </div>
    </Dialog>
  );
}
