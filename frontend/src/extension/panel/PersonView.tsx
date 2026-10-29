import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Link2 } from "lucide-react";
import { useState } from "react";

import { canEditProspect } from "@/features/prospects/access";
import { useGetCallOptions } from "@/shared/api/generated/calls/calls";
import { useLookupPerson } from "@/shared/api/generated/extension/extension";
import type { PersonLookup, ProspectListItem } from "@/shared/api/generated/model";
import { useGetProspectOptions } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { labelOf } from "@/shared/lib/picklists";
import { useMe } from "@/shared/session/me";
import { Button, Skeleton, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { linkProfile } from "./api";
import { AccountSummary, ProspectSummary, Section } from "./Cards";
import { AddProspect } from "./AddProspect";
import { CompanyNotFound } from "./CompanyView";
import { LinkedInStatus } from "./LinkedInStatus";

const FIVE_MINUTES = 5 * 60_000;

/** "Pravalika", "Pravalika and Dyuthith", "Pravalika, Dyuthith and Jacob", "Pravalika, Dyuthith and 2 others". */
function people(names: string[]): string {
  if (names.length <= 2) return names.join(" and ");
  if (names.length === 3) return `${names[0]}, ${names[1]} and ${names[2]}`;
  return `${names[0]}, ${names[1]} and ${names.length - 2} others`;
}

/** Someone else works this person or their account: say who before the rep reaches out. */
function Warning({ lookup, meId }: { lookup: PersonLookup; meId: string | undefined }) {
  const p = lookup.prospect;
  const owners = p ? [p.sdr, p.owner].filter((person) => person !== null) : (lookup.company?.team ?? []);
  if (!owners.length || owners.some((person) => person?.id === meId)) return null;
  const names = people(owners.map((person) => person?.name ?? ""));
  return (
    <p className="flex gap-2 rounded-lg border border-warning/40 bg-warning-soft p-2.5 text-xs text-fg">
      <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" />
      {p ? `${names} ${owners.length > 1 ? "work" : "works"} this prospect. Check with them before you reach out.` : `${names} already ${owners.length > 1 ? "work" : "works"} ${lookup.company?.account.name}.`}
    </p>
  );
}

function PossibleMatch({ prospect, url, onLinked }: { prospect: ProspectListItem; url: string; onLinked: () => void }) {
  const [saving, setSaving] = useState(false);
  const link = async () => {
    setSaving(true);
    try {
      await linkProfile(prospect.id, url);
      toast.success(`Profile saved on ${prospect.name}`);
      onLinked();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save. Try again.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flex items-start justify-between gap-2 border-t border-line-subtle pt-2 first:border-0 first:pt-0">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-fg">{prospect.name}</p>
        <p className="truncate text-xs text-fg-muted">{[prospect.title, prospect.account?.name].filter(Boolean).join(" · ")}</p>
      </div>
      <Button size="xs" variant="secondary" loading={saving} onClick={() => void link()}>
        <Link2 /> It's them
      </Button>
    </div>
  );
}

/** A LinkedIn profile: who they are in the CRM, one-tap LinkedIn steps, or adding them. */
export function PersonView({ context }: { context: PageContext }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const params = { linkedin: context.url, ...(context.name ? { name: context.name } : {}), ...(context.company ? { company: context.company } : {}) };
  const lookup = useLookupPerson(params, { query: { staleTime: 30_000 } });
  const { data: calls } = useGetCallOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const refresh = () => void queryClient.invalidateQueries();

  if (lookup.isLoading) return <Skeleton className="h-40" />;
  if (!lookup.data) return <p className="text-sm text-fg-muted">Couldn't look them up. Reload the LinkedIn page and try again.</p>;
  const { prospect, possible, company } = lookup.data;

  return (
    <div className="flex flex-col gap-3">
      <Warning lookup={lookup.data} meId={me?.id} />
      {prospect ? (
        <Section title="Prospect">
          <ProspectSummary
            prospect={prospect}
            statusLabel={prospect.status ? (labelOf(options?.statuses, prospect.status) ?? undefined) : undefined}
            linkedinLabel={prospect.linkedin_status ? (labelOf(calls?.linkedin_outcomes, prospect.linkedin_status) ?? undefined) : undefined}
          />
          {canEditProspect(me, prospect) ? (
            <div className="flex flex-col gap-1.5 border-t border-line-subtle pt-2">
              <p className="text-xs text-fg-muted">Log what you just did on LinkedIn</p>
              <LinkedInStatus prospect={prospect} outcomes={calls?.linkedin_outcomes} onLogged={refresh} />
            </div>
          ) : null}
        </Section>
      ) : possible.length ? (
        <Section title="Is this them?">
          {possible.map((item) => (
            <PossibleMatch key={item.id} prospect={item} url={context.url} onLinked={refresh} />
          ))}
        </Section>
      ) : null}
      {!prospect && company ? (
        <Section title={possible.length ? "Or add them" : "Not in the CRM yet"}>
          <AddProspect context={context} company={company} onAdded={refresh} />
        </Section>
      ) : null}
      {company ? (
        <Section title="Account">
          <AccountSummary card={company} />
        </Section>
      ) : prospect ? null : (
        <CompanyNotFound name={context.company} onAdded={refresh} />
      )}
    </div>
  );
}
