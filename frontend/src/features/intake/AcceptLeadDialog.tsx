import { useState } from "react";
import { Link } from "react-router-dom";

import { useMarketingChannels } from "@/features/marketing/useChannels";
import { decideInboundLead } from "@/shared/api/generated/intake/intake";
import type { InboundLead } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { assignAccount, assignProspect } from "@/shared/api/legacy";
import { addLeadWithNewAccount } from "@/shared/api/legacyMarketing";
import { createProspect } from "@/shared/api/legacyProspects";
import { channelFor, filedChannel, parseChannel, secondChoices, secondKind, serializeChannel } from "@/shared/lib/channels";
import { useMe } from "@/shared/session/me";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { acceptPath, leadName, setsAccountOwner } from "./leads";
import { ReviewSnapshot } from "./ReviewSnapshot";
import { RoutingPick } from "./RoutingPick";
import { useLeadRouting, type RoutingChoice } from "./useRouting";

const EXPLAIN = {
  existing: "This person is already a prospect, so accepting would make a second one. Mark it a duplicate instead.",
  marketing_account: "Adds them to this Marketing Inbound account as a prospect, filed under the lead's channel.",
  sales_account: "Adds them to this sales account as a prospect with its owners. Marketing never takes over a sales account, so the channel stays on the inbox lead.",
  new: "Creates the company as a Marketing Inbound account and adds them to it. Its research starts as for any account added by hand, which can use Apollo and Hunter credits.",
} as const;

/** Sets the owner the routing chose; a failure here doesn't undo the accept, it says what's left to do. */
async function assignOwner(choice: RoutingChoice, accountId: string | null | undefined, prospectId: string, setsAccount: boolean) {
  if (!choice.assigneeId || choice.inherited) return;
  try {
    if (choice.ownsAccount && accountId && setsAccount) await assignAccount(accountId, choice.role, choice.assigneeId);
    await assignProspect(prospectId, choice.role, choice.assigneeId);
  } catch (problem) {
    toast.warning("Accepted, but the owner wasn't set", { description: isApiError(problem) ? problem.message : "An admin can assign it from the account." });
  }
}

/** Accept a lead through the same checks as adding a prospect by hand, route it to its rep, then record it in the inbox. */
export function AcceptLeadDialog({ lead, admin, onClose, onDone }: { lead: InboundLead; admin: boolean; onClose: () => void; onDone: () => void }) {
  const path = acceptPath(lead);
  const routing = useLeadRouting(lead, path);
  const { data: me } = useMe();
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
  // A marketing lead needs its channel's option; one filed before the channel had options asks for it here.
  const channels = useMarketingChannels(needsAdmin);
  const [option, setOption] = useState("");
  const parsed = parseChannel(lead.channel);
  const filedUnder = channelFor(channels, parsed.base);
  const pickOption = needsAdmin && !parsed.detail && secondKind(filedUnder) === "option";
  const person = {
    first_name: draft.first_name.trim(),
    last_name: draft.last_name.trim(),
    email: draft.email.trim() || null,
    phone: draft.phone.trim() || null,
    title: draft.title.trim() || null,
    linkedin_url: lead.linkedin_url || null,
  };
  const channel = pickOption ? serializeChannel(parsed.base, option, channels) : filedChannel(lead.channel, channels);

  const run = async (status: "accepted" | "duplicate") => {
    setBusy(true);
    setError(null);
    try {
      if (status === "duplicate") {
        await decideInboundLead(lead.id, { status, reason: "existing prospect", prospect_id: lead.prospect?.id ?? null, nudge: true });
      } else {
        const account = lead.account;
        let created: { id: string; company_id?: string };
        if (path === "new") {
          created = (await addLeadWithNewAccount({ ...person, account_name: draft.company.trim(), website: draft.website.trim(), marketing_channel: channel })) as {
            id: string;
            company_id?: string;
          };
        } else if (account) {
          created = await createProspect({ ...person, company_id: account.id, marketing_channel: channel }, path === "marketing_account" ? "marketing" : undefined);
        } else {
          throw new Error("This lead has no account to add it to.");
        }
        const accountId = path === "new" ? created.company_id : account?.id;
        const { choice } = routing;
        await decideInboundLead(lead.id, {
          status,
          prospect_id: created.id,
          account_id: accountId ?? null,
          assignee_id: choice.assigneeId,
          routing_reason: choice.assigneeId ? choice.reason : null,
          territory: choice.territory,
        });
        // A sales (maybe shared) account's own owners are the sourcing team's: the marketing role leaves them be.
        await assignOwner(choice, accountId, created.id, setsAccountOwner(path, Boolean(me?.is_admin && !me.view_only)));
      }
      toast.success(status === "duplicate" ? "Marked as a duplicate and the team is nudged" : `${leadName(lead)} is now a prospect`);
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
              Mark as duplicate and nudge team
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={busy || blocked || !person.first_name || (pickOption && !option) || (path === "new" && !(draft.company.trim() && draft.website.trim() && routing.where))}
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
        {lead.state ? <ReviewSnapshot lead={lead} /> : null}
        {blocked ? (
          <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-fg">Only admins and the marketing team can add leads to marketing accounts, so one of them needs to accept this one.</p>
        ) : null}
        {path === "existing" && lead.prospect ? (
          <Link to={`/prospects/${lead.prospect.id}`} target="_blank" rel="noopener noreferrer" className="text-sm text-fg underline underline-offset-2">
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
            <RoutingPick lead={lead} isNew={path === "new"} routing={routing} />
            <p className="text-xs text-fg-muted">Channel: {lead.channel_label ?? "Other · Website"}</p>
            {pickOption && filedUnder ? (
              <Field label={`${filedUnder.label} option`} hint="This channel has options now; pick the one this lead came from.">
                <Select value={option} onChange={(event) => setOption(event.target.value)}>
                  <option value="">Pick the option</option>
                  {secondChoices(filedUnder, [], "").map((choice) => (
                    <option key={choice} value={choice}>
                      {choice}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </>
        )}
      </div>
    </Dialog>
  );
}
