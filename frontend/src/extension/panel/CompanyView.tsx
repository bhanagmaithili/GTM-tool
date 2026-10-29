import { useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { useState } from "react";

import { labelFor, statusColor, tierColor } from "@/features/accounts/labels";
import { useGetAccountOptions } from "@/shared/api/generated/accounts/accounts";
import { useLookupCompany } from "@/shared/api/generated/extension/extension";
import type { CompanyCard } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { addAccount } from "@/shared/api/legacyAccounts";
import { Button, Field, IconMark, Input, Skeleton, Tag, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { saveSignal, type SignalType } from "./api";
import { AccountFields, AccountPanel, OpenInCrm, Panel, RecordHeader } from "./Cards";
import { Chip } from "./Chip";

const FIVE_MINUTES = 5 * 60_000;
const SIGNALS: { value: SignalType; label: string }[] = [
  { value: "jobs", label: "Hiring" },
  { value: "news", label: "News" },
  { value: "funding", label: "Funding" },
  { value: "pr", label: "Launch" },
];

/** The page as a buying signal on the account: a job post is "Hiring", anything else the rep picks. */
function SignalForm({ card, context }: { card: CompanyCard; context: PageContext }) {
  const job = context.kind === "job";
  const [type, setType] = useState<SignalType>(job ? "jobs" : "news");
  const [title, setTitle] = useState(job && context.jobTitle ? `Hiring: ${context.jobTitle}` : context.title);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      await saveSignal({ company_id: card.account.id, signal_type: type, title: title.trim(), url: context.url, source: context.url.includes("linkedin.com") ? "linkedin" : "manual" });
      setSaved(true);
      toast.success(`Saved on ${card.account.name}`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };
  if (saved) return <p className="text-sm text-fg-muted">Saved. It shows under Signals on the account.</p>;
  return (
    <>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Kind of signal">
        {SIGNALS.map((signal) => (
          <Chip key={signal.value} pressed={type === signal.value} onClick={() => setType(signal.value)}>
            {signal.label}
          </Chip>
        ))}
      </div>
      <Field label="What it says">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <div className="flex justify-end">
        <Button size="sm" variant="primary" disabled={!title.trim()} loading={saving} onClick={() => void save()}>
          Save signal
        </Button>
      </div>
    </>
  );
}

/** Not in the CRM: add the company as an account, which the CRM then researches. */
export function CompanyNotFound({ name, domain, onAdded }: { name?: string; domain?: string; onAdded: () => void }) {
  const [draft, setDraft] = useState({ name: name ?? "", domain: domain ?? "" });
  const [saving, setSaving] = useState(false);
  const add = async () => {
    setSaving(true);
    try {
      await addAccount({ name: draft.name.trim(), domain: draft.domain.trim() || null });
      toast.success(`${draft.name.trim()} added. The CRM is researching it.`);
      onAdded();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "It wasn't added. Try again.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Panel title="Add the account">
      <Field label="Company">
        <Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
      </Field>
      <Field label="Website" hint="New accounts are researched like an import, which uses data credits.">
        <Input value={draft.domain} onChange={(e) => setDraft({ ...draft, domain: e.target.value })} placeholder="acme.com" />
      </Field>
      <div className="flex justify-end">
        <Button size="sm" variant="primary" disabled={!draft.name.trim()} loading={saving} onClick={() => void add()}>
          Add account
        </Button>
      </div>
    </Panel>
  );
}

const hostOf = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};

/** A company page, a job post or a website, laid out like the CRM's account page: the account, its fields, a signal. */
export function CompanyView({ context, quiet = false }: { context: PageContext; quiet?: boolean }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const website = context.kind === "other" ? context.url : context.website;
  const lookup = useLookupCompany({ ...(context.company ? { name: context.company } : {}), ...(website ? { domain: website } : {}) }, { query: { staleTime: 30_000 } });
  const { data: options } = useGetAccountOptions({ query: { staleTime: FIVE_MINUTES } });
  const refresh = () => void queryClient.invalidateQueries();

  if (lookup.isLoading) return <Skeleton className="h-48" />;
  if (!lookup.data) return <p className="text-sm text-fg-muted">Couldn't look this company up. Try again in a moment.</p>;
  const { company, possible } = lookup.data;
  if (!company && possible.length) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-fg-muted">{`${possible.length} accounts are called ${context.company}. Open the right one.`}</p>
        {possible.map((card) => (
          <AccountPanel key={card.account.id} card={card} options={options} />
        ))}
      </div>
    );
  }
  if (!company && quiet && !adding) {
    // Most websites aren't customers; offer the account without pushing a form at every page.
    return (
      <div className="flex items-center justify-between gap-2 rounded-lg border border-dashed border-line px-3 py-2 text-sm text-fg-muted">
        {`${hostOf(context.url)} isn't an account.`}
        <Button size="sm" variant="ghost" onClick={() => setAdding(true)}>
          Add it
        </Button>
      </div>
    );
  }
  if (!company) return <CompanyNotFound name={context.company} domain={website ? hostOf(website) : undefined} onAdded={refresh} />;
  const a = company.account;
  return (
    <div className="flex flex-col gap-4">
      <RecordHeader
        name={a.name}
        subtitle={[a.domain_unresolved ? null : a.domain, a.industry].filter(Boolean).join(" · ") || "Account"}
        mark={
          <IconMark className="size-9 rounded-lg">
            <Building2 />
          </IconMark>
        }
        tags={
          <>
            {a.icp_tier ? <Tag color={tierColor(a.icp_tier)}>{labelFor(options?.tiers, a.icp_tier) ?? a.icp_tier}</Tag> : null}
            {a.account_status ? <Tag color={statusColor(a.account_status)}>{labelFor(options?.statuses, a.account_status) ?? a.account_status}</Tag> : null}
            {a.shared || a.lead_origin === "marketing" ? <Tag color="green">Marketing</Tag> : null}
          </>
        }
        actions={<OpenInCrm path={`/accounts/${a.id}`} label="Open" />}
      />
      <Panel title="Details">
        <AccountFields card={company} options={options} />
      </Panel>
      <Panel title={context.kind === "job" ? "They're hiring" : "Save as a signal"}>
        <SignalForm key={context.url} card={company} context={context} />
      </Panel>
    </div>
  );
}
