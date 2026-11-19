import { useEventInvites } from "@/shared/api/generated/events/events";
import type { FunnelStage, RegisteredRow } from "@/shared/api/generated/model";
import { Badge, ErrorState, Skeleton } from "@/shared/ui";

const NOT_READ = "Not read here yet";

function Stage({ stage }: { stage: FunnelStage }) {
  return (
    <li className="flex min-w-32 flex-1 flex-col gap-1 rounded-md border p-3" data-testid={`invite-stage-${stage.key}`}>
      <span className="text-xs text-muted-foreground">{stage.label}</span>
      <span className="text-2xl font-semibold">{stage.count ?? NOT_READ}</span>
      {stage.note ? <span className="text-xs text-muted-foreground">{stage.note}</span> : null}
    </li>
  );
}

const MATCH_LABEL: Record<string, string> = { account: "Matched", not_matched: "Not matched", personal_email: "Personal address" };

/** Who signed up through the event's form, with no person's name and no full address: the work-email domain, the date and the account it matches (never guessed). A personal address shows only "Personal address" and the date. */
function RegisteredList({ rows }: { rows: RegisteredRow[] }) {
  if (rows.length === 0) return null;
  return (
    <details data-testid="invite-registered-list">
      <summary className="cursor-pointer text-sm font-medium">Who registered ({rows.length})</summary>
      <ul className="mt-1 flex flex-col gap-1 text-sm">
        {rows.map((r, at) => (
          <li key={`${r.domain ?? "personal"}-${at}`} className="flex flex-wrap items-center gap-2">
            {r.domain ? <span>{r.domain}</span> : null}
            <Badge>{MATCH_LABEL[r.match] ?? r.match}</Badge>
            {r.signed_up ? <span className="text-muted-foreground">{r.signed_up}</span> : null}
            {r.account_name ? <span>{r.account_name}</span> : null}
            {r.tier_1 ? <Badge>Tier 1</Badge> : null}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The event's invite funnel (invited, replied, registered, attended) and the personal-invite tasks given to deal owners. Read only: nothing here sends. A stage with no source says so. */
export function InvitesPanel({ eventId }: { eventId: string }) {
  const { data, isLoading, isError } = useEventInvites(eventId);
  if (isLoading) return <Skeleton className="h-24" />;
  if (isError || !data) return <ErrorState title="Couldn't load the invites" />;
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-wrap gap-2">{data.stages.map((s) => <Stage key={s.key} stage={s} />)}</ul>
      <RegisteredList rows={data.registered ?? []} />
      <div>
        <h4 className="mb-1 text-sm font-medium">Personal invites for deal owners</h4>
        {data.personal_invites.length === 0 ? (
          <p className="text-sm text-muted-foreground">None. Accounts with an open deal get one when a sequence is started for them and the event tasks switch is on.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {data.personal_invites.map((t, at) => (
              <li key={`${t.account_id ?? "x"}-${at}`} className="flex items-center gap-2">
                <span>{t.account_name}</span>
                <span className="text-muted-foreground">{t.owner ? `owner ${t.owner.name}` : "no owner"}</span>
                <Badge>{t.status}</Badge>
              </li>
            ))}
          </ul>
        )}
      </div>
      <p className="text-xs text-muted-foreground">{data.note}</p>
    </div>
  );
}
