import { useState } from "react";
import { Link } from "react-router-dom";

import { useGetAccountEngagement } from "@/shared/api/generated/accounts/accounts";
import type { CommitteeMember, CommitteeRole } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { Avatar, Skeleton, Tooltip } from "@/shared/ui";
import { coverage, memberTouches } from "../committee";
import { isSenior } from "./seniority";

const SHOWN = 8;
const REQUIRED = new Set(["economic_buyer", "champion"]);

function PersonRow({ person, back }: { person: CommitteeMember; back: object }) {
  const touches = memberTouches(person);
  return (
    <Link to={`/prospects/${person.id}`} state={back} className="group flex min-w-0 flex-wrap items-center gap-x-2 text-sm">
      {/* When the width runs out the touch line drops below, so it never squeezes the name away. */}
      <span className="flex max-w-full min-w-0 items-center gap-2">
        <Avatar name={person.name} size="sm" />
        <span className="min-w-0 truncate">
          <span className="font-medium text-fg group-hover:underline">{person.name}</span>
          {person.title ? <span className="text-fg-muted"> · {person.title}</span> : null}
        </span>
      </span>
      <span className={touches ? "ml-auto shrink-0 text-xs text-fg-muted tabular-nums" : "ml-auto shrink-0 text-xs text-warning"}>{touches ?? "Not reached"}</span>
    </Link>
  );
}

/** Who to show when there are more than fit: the roles take turns, so one big role can't push the others off. */
function share(roles: CommitteeRole[]): Map<string, CommitteeMember[]> {
  const shown = new Map(roles.map((role) => [role.persona, [] as CommitteeMember[]]));
  let room = SHOWN;
  for (let turn = 0; room > 0 && roles.some((role) => role.people.length > turn); turn += 1) {
    for (const role of roles) {
      if (room > 0 && role.people[turn]) {
        shown.get(role.persona)?.push(role.people[turn]);
        room -= 1;
      }
    }
  }
  return shown;
}

/** The buying committee as roles and gaps. A required role only reads as empty when nobody untagged could be filling it. */
export function Committee({ account, openTab }: { account: { id: string; name: string }; openTab: (tab: string) => void }) {
  const engagement = useGetAccountEngagement(account.id);
  const [showUntagged, setShowUntagged] = useState(false);
  const e = engagement.data;
  if (engagement.isLoading) return <Skeleton className="h-32" />;
  if (!e) return null;

  const { covered, total } = coverage(e);
  const back = { backTo: `/accounts/${account.id}`, backLabel: account.name };
  const named = e.committee.filter((role) => role.persona !== "unknown");
  const ordered: CommitteeRole[] = [...named.filter((role) => REQUIRED.has(role.persona)), ...named.filter((role) => !REQUIRED.has(role.persona) && role.people.length)];
  const untagged = e.committee.find((role) => role.persona === "unknown")?.people ?? [];
  const senior = untagged.filter((person) => isSenior(person.title));
  const shown = share(ordered);
  // Said once: the gap is the same for every empty required role.
  let explained = false;

  return (
    <section data-tour="account-committee" aria-label="Buying committee">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Buying committee</h2>
        <span className="text-xs text-fg-muted tabular-nums">
          {covered} of {total} roles{e.untouched ? ` · ${e.untouched} not reached` : ""}
        </span>
      </div>
      <ul className="flex flex-col gap-1.5">
        {ordered.map((role) => {
          const people = shown.get(role.persona) ?? [];
          const more = role.people.length - people.length;
          return (
            <li key={role.persona} className="grid grid-cols-[minmax(0,1fr)] gap-1 sm:grid-cols-[8.5rem_minmax(0,1fr)]">
              <Tooltip content={role.hint ?? role.label}>
                <span className="truncate pt-0.5 text-sm text-fg-muted">{role.label}</span>
              </Tooltip>
              {role.people.length ? (
                <div className="flex min-w-0 flex-col gap-1">
                  {people.map((person) => (
                    <PersonRow key={person.id} person={person} back={back} />
                  ))}
                  {more ? (
                    <button type="button" className="self-start text-xs text-fg-muted hover:text-fg hover:underline" onClick={() => openTab("prospects")}>
                      +{more} more
                    </button>
                  ) : null}
                </div>
              ) : senior.length ? (
                explained ? (
                  <p className="text-sm text-fg-muted">Not tagged yet</p>
                ) : (
                  ((explained = true),
                  (
                    <p className="text-sm text-fg-muted">
                      Not tagged yet: {senior.length} senior {senior.length === 1 ? "person has" : "people have"} no role.{" "}
                      <button type="button" className="text-accent hover:underline" onClick={() => openTab("prospects")}>
                        Tag roles →
                      </button>
                    </p>
                  ))
                )
              ) : (
                <p className="text-sm text-warning">No one yet</p>
              )}
            </li>
          );
        })}
        {untagged.length ? (
          <li className="grid grid-cols-[minmax(0,1fr)] gap-1 sm:grid-cols-[8.5rem_minmax(0,1fr)]">
            <span className="pt-0.5 text-sm text-fg-muted">Not tagged yet</span>
            <div className="flex min-w-0 flex-col gap-1">
              <button type="button" aria-expanded={showUntagged} className="self-start text-sm text-fg-muted hover:text-fg hover:underline" onClick={() => setShowUntagged(!showUntagged)}>
                {untagged.length} {untagged.length === 1 ? "person" : "people"}
              </button>
              {showUntagged ? untagged.slice(0, SHOWN).map((person) => <PersonRow key={person.id} person={person} back={back} />) : null}
            </div>
          </li>
        ) : null}
      </ul>
      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <span className="text-fg-muted">Who knows them</span>
        {e.relationships.length ? (
          e.relationships.map((link, index) => (
            <Tooltip key={link.person?.id ?? index} content={`${link.touches} touches either way in 90 days, the last ${formatRelative(link.last_at)}`}>
              <span className="inline-flex items-center gap-1 text-fg">
                <Avatar name={link.person?.name ?? "?"} size="sm" />
                {link.person?.name ?? "Former teammate"} <span className="text-xs text-fg-muted tabular-nums">{link.touches}</span>
              </span>
            </Tooltip>
          ))
        ) : (
          <span className="text-fg-subtle">Nobody on the team has worked it in 90 days</span>
        )}
        <button type="button" className="ml-auto text-xs text-accent hover:underline" onClick={() => openTab("prospects")}>
          See all {e.prospects} {e.prospects === 1 ? "person" : "people"}
          {e.rejected ? ` (${e.rejected} rejected)` : ""} →
        </button>
      </div>
    </section>
  );
}
