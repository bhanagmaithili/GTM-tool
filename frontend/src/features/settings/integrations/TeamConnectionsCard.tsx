import { Users } from "lucide-react";
import { Link } from "react-router-dom";

import { useGetTeamMailboxes } from "@/shared/api/generated/mailboxes/mailboxes";
import { Skeleton, Tag } from "@/shared/ui";
import { SettingsCard } from "../ui/SettingsCard";
import { personState } from "../mailboxes/mailboxState";

/** Who still has to connect or reconnect Gmail, at a glance; the full list is under Team. */
export function TeamConnectionsCard() {
  const team = useGetTeamMailboxes();
  if (team.isLoading) return <Skeleton className="h-24" />;
  if (!team.data) return null;
  const { people, connected, attention, missing } = team.data;
  const waiting = people.filter((person) => person.state !== "ok").slice(0, 6);
  return (
    <SettingsCard
      title="Team connections"
      icon={<Users aria-hidden className="size-4 text-fg-muted" />}
      status={<Tag color={missing || attention ? "amber" : "green"}>{missing || attention ? `${missing + attention} to fix` : "Everyone connected"}</Tag>}
      description={`${connected} of ${people.length} teammates have Gmail syncing. Their email and meetings only reach the CRM once they do.`}
      actions={
        <Link to="/settings/team" className="text-sm font-medium text-accent hover:underline">
          See everyone
        </Link>
      }
    >
      {waiting.length ? (
        <ul className="flex flex-col divide-y divide-line-subtle">
          {waiting.map((person) => {
            const state = personState(person.state);
            return (
              <li key={person.id} className="flex items-center justify-between gap-3 px-4 py-2">
                <span className="min-w-0 truncate text-sm text-fg">{person.name}</span>
                <Tag color={state.tone}>{state.label}</Tag>
              </li>
            );
          })}
        </ul>
      ) : null}
    </SettingsCard>
  );
}
