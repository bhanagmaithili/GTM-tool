import { UserSearch, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { canFindPeople } from "@/features/prospects/access";
import { EngagementPanel } from "@/features/engagement/EngagementPanel";
import { FindPeopleSheet } from "@/features/prospects/FindPeopleSheet";
import { useGetAccountEngagement } from "@/shared/api/generated/accounts/accounts";
import type { CommitteeRole } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { useMe } from "@/shared/session/me";
import { Avatar, Button, Card, CardBody, CardHeader, Skeleton, Tooltip } from "@/shared/ui";
import { coverage, memberTouches, roleSearch } from "./committee";

const SHOWN_PER_ROLE = 4;

interface Props {
  account: { id: string; name: string };
  openTab: (tab: string) => void;
}

/** How the account is engaging, on both sides: the same picture as a deal's, from all its prospects and live deals. */
export function AccountEngagementPanel({ accountId }: { accountId: string }) {
  const engagement = useGetAccountEngagement(accountId);
  return <EngagementPanel detail={engagement.data?.engagement} loading={engagement.isLoading} scope="account" />;
}

/** Who's in the buying committee and who isn't yet, how each of them is engaging, and who on the team knows them. */
export function BuyingCommittee({ account, openTab }: Props) {
  const { data: me } = useMe();
  const engagement = useGetAccountEngagement(account.id);
  const [finding, setFinding] = useState<CommitteeRole | null>(null);
  const e = engagement.data;
  if (engagement.isLoading) return <Skeleton className="h-48" />;
  if (!e) return null;

  const { covered, total } = coverage(e);
  const roles = e.committee.filter((role) => role.persona !== "unknown" || role.people.length);
  const back = { backTo: `/accounts/${account.id}`, backLabel: account.name };

  return (
    <Card>
      <CardHeader
        className="h-auto min-h-10 flex-wrap py-2"
        title={
          <span className="inline-flex items-center gap-2">
            <Users aria-hidden className="size-4 text-fg-muted" /> Buying committee
          </span>
        }
        actions={
          <span className="text-xs text-fg-muted tabular-nums">
            {covered} of {total} roles covered{e.untouched ? ` · ${e.untouched} not reached yet` : ""}
          </span>
        }
      />
      <CardBody className="flex flex-col gap-3">
        <ul className="flex flex-col divide-y divide-line-subtle">
          {roles.map((role) => (
            <li key={role.persona} className="grid grid-cols-[minmax(0,1fr)] gap-1.5 py-2 first:pt-0 sm:grid-cols-[9.5rem_minmax(0,1fr)]">
              <div className="min-w-0">
                <p className="text-sm font-medium text-fg">{role.persona === "unknown" ? "No role yet" : role.label}</p>
                {role.hint ? <p className="text-xs text-fg-subtle">{role.hint}</p> : null}
              </div>
              {role.people.length ? (
                <div className="flex flex-col gap-1">
                  {role.people.slice(0, SHOWN_PER_ROLE).map((person) => {
                    const touches = memberTouches(person);
                    return (
                      <Link key={person.id} to={`/prospects/${person.id}`} state={back} className="group flex min-w-0 items-center gap-2 text-sm">
                        <Avatar name={person.name} size="sm" />
                        <span className="min-w-0 truncate">
                          <span className="font-medium text-fg group-hover:underline">{person.name}</span>
                          {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
                        </span>
                        <span className={touches ? "ml-auto shrink-0 text-xs text-fg-muted tabular-nums" : "ml-auto shrink-0 text-xs text-warning"}>
                          {touches ?? "Not touched"}
                        </span>
                      </Link>
                    );
                  })}
                  {role.people.length > SHOWN_PER_ROLE ? (
                    <button type="button" className="self-start text-xs font-medium text-accent hover:underline" onClick={() => openTab("prospects")}>
                      +{role.people.length - SHOWN_PER_ROLE} more
                    </button>
                  ) : null}
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="text-warning">No one yet</span>
                  {canFindPeople(me) ? (
                    <Button size="sm" variant="ghost" onClick={() => setFinding(role)}>
                      <UserSearch /> Find a {role.label.toLowerCase()}
                    </Button>
                  ) : null}
                </div>
              )}
            </li>
          ))}
        </ul>

        <div className="flex flex-col gap-2 border-t border-line-subtle pt-3 text-sm">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-fg-muted">Who knows them</span>
            {e.relationships.length ? (
              e.relationships.map((link, index) => (
                <Tooltip key={link.person?.id ?? index} content={`${link.touches} touches either way in 90 days, the last ${formatRelative(link.last_at)}`}>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-line py-0.5 pr-2 pl-0.5">
                    <Avatar name={link.person?.name ?? "?"} size="sm" />
                    <span className="text-fg">{link.person?.name ?? "Former teammate"}</span>
                    <span className="text-xs text-fg-muted tabular-nums">{link.touches}</span>
                  </span>
                </Tooltip>
              ))
            ) : (
              <span className="text-fg-subtle">Nobody on the team has worked it in 90 days</span>
            )}
          </div>
        </div>
      </CardBody>
      {finding ? (
        <FindPeopleSheet
          open
          onOpenChange={(open) => {
            if (open) return;
            setFinding(null);
            void engagement.refetch();
          }}
          account={account}
          initialCriteria={roleSearch(finding)}
        />
      ) : null}
    </Card>
  );
}
