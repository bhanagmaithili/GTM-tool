import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Link2 } from "lucide-react";
import { useState } from "react";

import { canEditProspect } from "@/features/prospects/access";
import { useGetAccountOptions } from "@/shared/api/generated/accounts/accounts";
import { useGetCallOptions } from "@/shared/api/generated/calls/calls";
import { useLookupPerson } from "@/shared/api/generated/extension/extension";
import type { PersonLookup, ProspectListItem } from "@/shared/api/generated/model";
import { useGetProspectOptions } from "@/shared/api/generated/prospects/prospects";
import { isApiError } from "@/shared/api/http";
import { colorOf, labelOf } from "@/shared/lib/picklists";
import { useMe } from "@/shared/session/me";
import { Avatar, Button, KeyValue, Skeleton, Tag, toast } from "@/shared/ui";
import type { PageContext } from "../messages";
import { linkProfile } from "./api";
import { AccountPanel, Fields, OpenInCrm, Owner, Panel, RecordHeader } from "./Cards";
import { touch } from "./format";
import { AddProspect } from "./AddProspect";
import { AddPersonAndCompany } from "./AddPersonAndCompany";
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
  const verb = owners.length > 1 ? "work" : "works";
  return (
    <p role="note" className="flex gap-2 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-fg">
      <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
      {p ? `${names} ${verb} this prospect. Check with them before you reach out.` : `${names} already ${verb} ${lookup.company?.account.name}.`}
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
    <li className="flex items-center justify-between gap-3">
      <div className="flex min-w-0 items-center gap-2.5">
        <Avatar name={prospect.name} size="md" />
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-fg">{prospect.name}</p>
          <p className="truncate text-xs text-fg-muted">{[prospect.title, prospect.account?.name].filter(Boolean).join(" · ")}</p>
        </div>
      </div>
      <Button size="sm" variant="secondary" loading={saving} onClick={() => void link()}>
        <Link2 /> It's them
      </Button>
    </li>
  );
}

/** A LinkedIn profile, laid out like the CRM's prospect page: who they are, one-tap LinkedIn steps, owners, account. */
export function PersonView({ context, tabId }: { context: PageContext; tabId: number | null }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const params = { linkedin: context.url, ...(context.name ? { name: context.name } : {}), ...(context.company ? { company: context.company } : {}) };
  const lookup = useLookupPerson(params, { query: { staleTime: 30_000 } });
  const { data: calls } = useGetCallOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: options } = useGetProspectOptions({ query: { staleTime: FIVE_MINUTES } });
  const { data: accountOptions } = useGetAccountOptions({ query: { staleTime: FIVE_MINUTES } });
  const refresh = () => void queryClient.invalidateQueries();

  if (lookup.isLoading) return <Skeleton className="h-48" />;
  if (!lookup.data) return <p className="text-sm text-fg-muted">Couldn't look them up. Reload the LinkedIn page and try again.</p>;
  const { prospect: p, possible, company } = lookup.data;

  return (
    <div className="flex flex-col gap-4">
      {p ? (
        <RecordHeader
          name={p.name}
          subtitle={[p.title ?? "No title", p.account?.name].filter(Boolean).join(" · ")}
          tags={
            <>
              {p.status ? (
                <Tag color={colorOf(options?.statuses, p.status)} dot>
                  {labelOf(options?.statuses, p.status) ?? p.status}
                </Tag>
              ) : null}
              {p.linkedin_status ? <Tag color="blue">{`LinkedIn: ${labelOf(calls?.linkedin_outcomes, p.linkedin_status) ?? p.linkedin_status}`}</Tag> : null}
              {p.lead_origin === "marketing" ? <Tag color="green">Marketing</Tag> : null}
            </>
          }
          actions={<OpenInCrm path={`/prospects/${p.id}`} label="Open" />}
        />
      ) : (
        <RecordHeader name={context.name ?? "This person"} subtitle={context.headline ?? context.company ?? "LinkedIn profile"} tags={<Tag>Not in the CRM</Tag>} />
      )}
      <Warning lookup={lookup.data} meId={me?.id} />

      {p && canEditProspect(me, p) ? (
        <Panel title="Log a LinkedIn step">
          <LinkedInStatus prospect={p} outcomes={calls?.linkedin_outcomes} onLogged={refresh} />
        </Panel>
      ) : null}
      {p ? (
        <Panel title="Details">
          <Fields>
            <KeyValue label="SDR">
              <Owner person={p.sdr} />
            </KeyValue>
            <KeyValue label="AE">
              <Owner person={p.owner} />
            </KeyValue>
            <KeyValue label="Email">{p.email ?? <span className="text-fg-subtle">None yet</span>}</KeyValue>
            <KeyValue label="Last touch">{touch(p.last_touch_at)}</KeyValue>
          </Fields>
        </Panel>
      ) : null}

      {!p && possible.length ? (
        <Panel title="Is this them?">
          <ul className="flex flex-col gap-2.5">
            {possible.map((item) => (
              <PossibleMatch key={item.id} prospect={item} url={context.url} onLinked={refresh} />
            ))}
          </ul>
        </Panel>
      ) : null}
      {!p && company ? (
        <Panel title={possible.length ? "Or add them" : "Add as a prospect"}>
          <AddProspect context={context} company={company} onAdded={refresh} />
        </Panel>
      ) : null}
      {company ? <AccountPanel card={company} options={accountOptions} /> : p ? null : <AddPersonAndCompany context={context} tabId={tabId} onAdded={refresh} />}
    </div>
  );
}
