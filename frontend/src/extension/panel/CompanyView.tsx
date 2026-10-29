import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { useLookupCompany } from "@/shared/api/generated/extension/extension";
import type { CompanyCard } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { addAccount } from "@/shared/api/legacyAccounts";
import { cn } from "@/shared/lib/cn";
import { Button, Field, Input, Skeleton, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { saveSignal, type SignalType } from "./api";
import { AccountSummary, Section } from "./Cards";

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
  if (saved) return <p className="text-xs text-success">Saved. It shows under Signals on the account.</p>;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Kind of signal">
        {SIGNALS.map((signal) => (
          <button
            key={signal.value}
            type="button"
            aria-pressed={type === signal.value}
            onClick={() => setType(signal.value)}
            className={cn(
              "rounded-full border px-2.5 py-0.5 text-xs font-medium",
              type === signal.value ? "border-accent/40 bg-accent-soft text-fg" : "border-line text-fg-muted hover:text-fg",
            )}
          >
            {signal.label}
          </button>
        ))}
      </div>
      <Field label="What it says">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} />
      </Field>
      <Button size="sm" variant="secondary" disabled={!title.trim()} loading={saving} onClick={() => void save()}>
        Save as a signal
      </Button>
    </div>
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
    <Section title="Company not in the CRM">
      <Field label="Company">
        <Input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
      </Field>
      <Field label="Website" hint="Finds the right company and matches people's emails to it.">
        <Input value={draft.domain} onChange={(e) => setDraft({ ...draft, domain: e.target.value })} placeholder="acme.com" />
      </Field>
      <Button size="sm" variant="secondary" disabled={!draft.name.trim()} loading={saving} onClick={() => void add()}>
        Add as an account
      </Button>
      <p className="text-xs text-fg-subtle">New accounts are researched like an import, which uses data credits.</p>
    </Section>
  );
}

const hostOf = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};

/** A company page, a job post, or any website: its account, who works it, and saving the page as a signal. */
export function CompanyView({ context, quiet = false }: { context: PageContext; quiet?: boolean }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const website = context.kind === "other" ? context.url : context.website;
  const lookup = useLookupCompany({ ...(context.company ? { name: context.company } : {}), ...(website ? { domain: website } : {}) }, { query: { staleTime: 30_000 } });
  const refresh = () => void queryClient.invalidateQueries();

  if (lookup.isLoading) return <Skeleton className="h-40" />;
  if (!lookup.data) return <p className="text-sm text-fg-muted">Couldn't look this company up. Try again in a moment.</p>;
  const { company, possible } = lookup.data;
  if (!company && possible.length) {
    return (
      <Section title="A few accounts have this name">
        {possible.map((card) => (
          <div key={card.account.id} className="border-t border-line-subtle pt-2 first:border-0 first:pt-0">
            <AccountSummary card={card} />
          </div>
        ))}
      </Section>
    );
  }
  if (!company && quiet && !adding) {
    // Most websites aren't customers; offer the account without pushing a form at every page.
    return (
      <p className="flex items-center justify-between gap-2 rounded-lg border border-dashed border-line px-3 py-2 text-xs text-fg-muted">
        {`${hostOf(context.url)} isn't an account.`}
        <Button size="xs" variant="ghost" onClick={() => setAdding(true)}>
          Add it
        </Button>
      </p>
    );
  }
  if (!company) return <CompanyNotFound name={context.company} domain={website ? hostOf(website) : undefined} onAdded={refresh} />;
  return (
    <div className="flex flex-col gap-3">
      <Section title="Account">
        <AccountSummary card={company} />
      </Section>
      <Section title={context.kind === "job" ? "They're hiring" : "Something worth noting?"}>
        <SignalForm key={context.url} card={company} context={context} />
      </Section>
    </div>
  );
}
