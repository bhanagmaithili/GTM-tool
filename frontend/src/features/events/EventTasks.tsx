import { RecordTasks } from "@/features/tasks/RecordTasks";
import { useListTeamMembers } from "@/shared/api/generated/team/team";
import { useMe } from "@/shared/session/me";

/** The event's own to-dos (its checklist's tasks and any added by hand), the same list as on a prospect or deal; adding one is for people who can edit the event. */
export function EventTasks({ eventId, name, canEdit }: { eventId: string; name: string; canEdit: boolean }) {
  const team = useListTeamMembers({ query: { staleTime: 5 * 60_000 } }).data;
  const meId = useMe().data?.id;
  return <RecordTasks entityType="event" entityId={eventId} name={name} team={team} meId={meId} canEdit={canEdit} />;
}
