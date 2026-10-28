import { MailCheck } from "lucide-react";

import { useGetTeamMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import type { PersonMailboxes } from "@/shared/api/generated/model";
import { formatRelative } from "@/shared/lib/format";
import { ErrorState, Skeleton, Tag } from "@/shared/ui";
import { SettingsCard } from "@/features/settings/ui/SettingsCard";
import { mailboxState, personState } from "./mailboxState";

function Person({ person }: { person: PersonMailboxes }) {
  const state = personState(person.state);
  return (
    <div className="flex flex-col gap-1.5 px-4 py-3 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
      <div className="min-w-0">
        <p className="truncate text-sm text-fg">{person.name}</p>
        <p className="truncate text-xs text-fg-muted">{person.email}</p>
      </div>
      <div className="flex min-w-0 flex-col gap-1 sm:items-end">
        {person.mailboxes.length ? (
          person.mailboxes.map((box) => {
            const s = mailboxState(box.state);
            return (
              <div key={box.id} className="flex min-w-0 flex-wrap items-center gap-2 text-xs text-fg-muted sm:justify-end" title={box.last_error ?? s.hint}>
                <span className="truncate text-fg">{box.address}</span>
                <Tag color={s.tone}>{s.label}</Tag>
                <span>{box.last_synced_at ? `synced ${formatRelative(box.last_synced_at)}` : "never synced"}</span>
              </div>
            );
          })
        ) : (
          <Tag color={state.tone}>{state.label}</Tag>
        )}
      </div>
    </div>
  );
}

/** Whose mailbox is connected: since Zippy CC was retired, a rep's own mailbox is the only way their email reaches the CRM. */
export function TeamMailboxesCard() {
  const team = useGetTeamMailboxes();
  if (team.isLoading) return <Skeleton className="h-64" />;
  if (team.error || !team.data) return <ErrorState title="Couldn't load the team's mailboxes" />;
  const { people, connected, attention, missing } = team.data;
  return (
    <SettingsCard
      title="Team mailboxes"
      icon={<MailCheck aria-hidden className="size-4 text-fg-muted" />}
      status={missing || attention ? <Tag color="amber">{[missing ? `${missing} not connected` : null, attention ? `${attention} need attention` : null].filter(Boolean).join(", ")}</Tag> : <Tag color="green">Everyone connected</Tag>}
      description={`Email reaches the CRM only from each person's connected Gmail: everyone who emails prospects connects every mailbox they send from (beacon.li, beaconli.com). ${connected} of ${people.length} connected.`}
    >
      {people.map((person) => (
        <Person key={person.id} person={person} />
      ))}
    </SettingsCard>
  );
}
