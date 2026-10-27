import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { AccountPicker, type PickedAccount } from "@/features/accounts/AccountPicker";
import { useGetDealOptions } from "@/shared/api/generated/deals/deals";
import { isApiError } from "@/shared/api/http";
import { createProspect } from "@/shared/api/legacyProspects";
import { Button, Dialog, Field, Input, Select, toast } from "@/shared/ui";
import { useRefreshProspects } from "./useRefreshProspects";

interface Props {
  onClose: () => void;
  /** Marketing Inbound leads need a channel and a marketing account. */
  origin?: "marketing";
  account?: PickedAccount;
}

const blank = { first: "", last: "", email: "", phone: "", title: "", linkedin: "", channel: "", detail: "" };

/** Add one person by hand: the account they work at, and how to reach them. */
export function AddProspectDialog({ onClose, origin, account: initialAccount }: Props) {
  const navigate = useNavigate();
  const refresh = useRefreshProspects();
  const marketing = origin === "marketing";
  const { data: dealOptions } = useGetDealOptions({ query: { enabled: marketing, staleTime: 5 * 60_000 } });
  const [form, setForm] = useState(blank);
  const [account, setAccount] = useState<PickedAccount | null>(initialAccount ?? null);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<typeof blank>) => setForm((current) => ({ ...current, ...patch }));

  const needsDetail = form.channel === "events" || form.channel === "other";
  const problem = !account
    ? "Pick their account"
    : !form.first.trim() && !form.last.trim()
      ? "Give them a name"
      : marketing && (!form.first.trim() || !form.last.trim())
        ? "Marketing leads need a first and last name"
        : marketing && (!form.channel || (needsDetail && !form.detail.trim()))
          ? "Pick the channel they came from"
          : null;

  const save = async () => {
    setTried(true);
    if (problem || !account) return;
    setSaving(true);
    try {
      const created = await createProspect(
        {
          first_name: form.first.trim(),
          last_name: form.last.trim(),
          email: form.email.trim() || null,
          phone: form.phone.trim() || null,
          title: form.title.trim() || null,
          linkedin_url: form.linkedin.trim() || null,
          company_id: account.id,
          ...(marketing ? { marketing_channel: needsDetail ? `${form.channel}:${form.detail.trim()}` : form.channel } : {}),
        },
        origin,
      );
      const name = `${form.first} ${form.last}`.trim();
      refresh();
      toast.success(`${name} added`, { action: { label: "Open", onClick: () => navigate(`/prospects/${created.id}`) } });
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
          {tried && problem ? <span className="mr-auto self-center text-sm text-danger">{problem}</span> : null}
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
        <Field label="Account" className="sm:col-span-2">
          <AccountPicker value={account} onChange={setAccount} invalid={tried && !account} />
        </Field>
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
