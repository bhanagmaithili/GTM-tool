import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { isApiError } from "@/shared/api/http";
import { addLeadWithNewAccount } from "@/shared/api/legacyMarketing";
import { createProspect } from "@/shared/api/legacyProspects";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

interface Props {
  onClose: () => void;
  /** Marketing Inbound leads need a channel and a marketing account. */
  origin?: "marketing";
  account?: PickedAccount;
  /** Admins adding a marketing lead may create its company at the same time. */
  allowNewAccount?: boolean;
  onAdded?: () => void;
}

const blank = { first: "", last: "", email: "", phone: "", title: "", linkedin: "", channel: "", detail: "" };
const host = (website: string) =>
  website
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .replace(/^www\./, "")
    .split("/")[0];

/** Add one person by hand: the account they work at, and how to reach them. */
export function AddProspectDialog({ onClose, origin, account: initialAccount, allowNewAccount, onAdded }: Props) {
  const navigate = useNavigate();
  const refresh = useRefreshProspects();
  const marketing = origin === "marketing";
  const { data: dealOptions } = useGetDealOptions({ query: { enabled: marketing, staleTime: 5 * 60_000 } });
  const [form, setForm] = useState(blank);
  const [account, setAccount] = useState<PickedAccount | null>(initialAccount ?? null);
  // A company that isn't in the CRM yet, created together with the lead.
  const [company, setCompany] = useState<{ name: string; website: string } | null>(null);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<typeof blank>) => setForm((current) => ({ ...current, ...patch }));

  const needsDetail = form.channel === "events" || form.channel === "other";
  const problem = company
    ? !company.name.trim()
      ? "Name the company"
      : !host(company.website).includes(".")
        ? "Add the company's website, like acme.com"
        : null
    : !account
      ? "Pick their account"
      : null;
  const personProblem =
    !form.first.trim() && !form.last.trim()
      ? "Give them a name"
      : marketing && (!form.first.trim() || !form.last.trim())
        ? "Marketing leads need a first and last name"
        : marketing && (!form.channel || (needsDetail && !form.detail.trim()))
          ? "Pick the channel they came from"
          : null;
  const blocker = problem ?? personProblem;
  const channel = needsDetail ? `${form.channel}:${form.detail.trim()}` : form.channel;

  const person = {
    first_name: form.first.trim(),
    last_name: form.last.trim(),
    email: form.email.trim() || null,
    phone: form.phone.trim() || null,
    title: form.title.trim() || null,
    linkedin_url: form.linkedin.trim() || null,
  };
  const add = (onAccount: PickedAccount | null) => {
    if (company) return addLeadWithNewAccount({ ...person, account_name: company.name.trim(), website: company.website.trim(), marketing_channel: channel });
    return onAccount ? createProspect({ ...person, company_id: onAccount.id, ...(marketing ? { marketing_channel: channel } : {}) }, origin) : null;
  };

  const save = async () => {
    setTried(true);
    if (blocker) return;
    setSaving(true);
    try {
      const created = await add(account);
      if (!created) return;
      const name = `${form.first} ${form.last}`.trim();
      refresh();
      onAdded?.();
      toast.success(company ? `${name} and ${company.name.trim()} added` : `${name} added`, {
        description: company ? "The company's research and enrichment have started." : undefined,
        action: { label: "Open", onClick: () => navigate(`/prospects/${created.id}`) },
      });
      onClose();
    } catch (error) {
      toast.error(isApiError(error) && error.status === 409 ? "Someone with that email is already a prospect" : error instanceof Error ? error.message : "They weren't added");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !saving && onClose()}
      title={marketing ? "Add a marketing lead" : "Add a prospect"}
      description="Persona and time zone are worked out for you; enrich them afterwards for the rest."
      footer={
        <>
          {tried && blocker ? <span className="mr-auto self-center text-sm text-danger">{blocker}</span> : null}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>
            Add
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="First name">
          <Input value={form.first} onChange={(e) => set({ first: e.target.value })} autoFocus />
        </Field>
        <Field label="Last name">
          <Input value={form.last} onChange={(e) => set({ last: e.target.value })} />
        </Field>
        <Field label={company ? "Company" : "Account"} className="sm:col-span-2">
          {company ? (
            <div className="grid gap-2 sm:grid-cols-2">
              <Input aria-label="Company name" placeholder="Company name" value={company.name} onChange={(e) => setCompany({ ...company, name: e.target.value })} />
              <Input aria-label="Website" placeholder="Website, like acme.com" value={company.website} onChange={(e) => setCompany({ ...company, website: e.target.value })} />
            </div>
          ) : (
            <AccountPicker value={account} onChange={setAccount} invalid={tried && !account} />
          )}
        </Field>
        {marketing && allowNewAccount ? (
          <div className="-mt-1 flex flex-col gap-1 text-xs sm:col-span-2">
            <button type="button" className="self-start text-accent hover:underline" onClick={() => setCompany(company ? null : { name: "", website: "" })}>
              {company ? "Pick a company that's already in the CRM" : "Company isn't in the CRM yet? Add it with the lead"}
            </button>
            {company ? <span className="text-fg-muted">Adding it starts its research and enrichment, as adding an account by hand does (uses Apollo credits).</span> : null}
          </div>
        ) : null}
        <Field label="Title">
          <Input value={form.title} onChange={(e) => set({ title: e.target.value })} />
        </Field>
        <Field label="Email">
          <Input type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} />
        </Field>
        <Field label="Phone">
          <Input type="tel" value={form.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
        <Field label="LinkedIn">
          <Input value={form.linkedin} onChange={(e) => set({ linkedin: e.target.value })} placeholder="linkedin.com/in/…" />
        </Field>
        {marketing ? (
          <>
            <Field label="Channel">
              <Select value={form.channel} onChange={(e) => set({ channel: e.target.value, detail: "" })}>
                <option value="">Where did they come from?</option>
                {dealOptions?.marketing_sources.map((source) => (
                  <option key={source.value} value={source.value}>
                    {source.label}
                  </option>
                ))}
              </Select>
            </Field>
            {form.channel === "events" ? (
              <Field label="Event">
                <Select value={form.detail} onChange={(e) => set({ detail: e.target.value })}>
                  <option value="">Pick the event</option>
                  {dealOptions?.events.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : form.channel === "other" ? (
              <Field label="Which channel">
                <Input value={form.detail} onChange={(e) => set({ detail: e.target.value })} />
              </Field>
            ) : null}
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
