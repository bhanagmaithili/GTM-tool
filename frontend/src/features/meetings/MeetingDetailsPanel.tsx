import { Link } from "react-router-dom";

import type { MeetingDetail, MeetingOptions } from "@/shared/api/generated/model";
import { formatDateTime, formatRelative, humanize } from "@/shared/lib/format";
import { labelOf } from "@/shared/lib/picklists";
import { Button, InlineEdit, Input, KeyValue } from "@/shared/ui";
import { toLocalInput } from "./meetingTime";
import type { MeetingActions } from "./useMeetingActions";

const SOURCES: Record<string, string> = { google_calendar: "Google Calendar", tldv: "tl;dv", fireflies: "Fireflies", manual: "Added by hand" };

interface Props {
  meeting: MeetingDetail;
  options: MeetingOptions | undefined;
  actions: MeetingActions;
  canEdit: boolean;
  now: Date;
  stageLabel: string | null;
  onLink: () => void;
}

/** The facts, edited in place. Synced meetings keep their time and title from the calendar. */
export function MeetingDetailsPanel({ meeting: m, options, actions, canEdit, now, stageLabel, onLink }: Props) {
  const synced = m.source === "google_calendar" || m.source === "tldv";
  const save = (change: Parameters<MeetingActions["save"]>[1], done: string) => actions.save(m.id, change, done);
  return (
    <dl className="flex flex-col gap-1 p-4 md:p-5">
      <h2 className="mb-1 text-sm font-semibold text-fg">Details</h2>
      <KeyValue label="When">
        {canEdit && !synced ? (
          <Input
            type="datetime-local"
            aria-label="When"
            defaultValue={m.scheduled_at ? toLocalInput(new Date(m.scheduled_at)) : ""}
            onBlur={(e) => e.target.value && void save({ scheduled_at: new Date(e.target.value).toISOString() }, "Time saved")}
            className="h-7"
          />
        ) : (
          <span title={synced ? `Set in ${SOURCES[m.source ?? ""]}` : undefined}>{m.scheduled_at ? formatDateTime(m.scheduled_at) : "No date set"}</span>
        )}
      </KeyValue>
      <KeyValue label="Type">
        <InlineEdit
          kind="select"
          label="Type"
          value={m.type}
          options={options?.types}
          display={labelOf(options?.types, m.type) ?? m.type ?? undefined}
          readOnly={!canEdit}
          onSave={(next) => save({ meeting_type: next ?? "other" }, "Type saved")}
        />
      </KeyValue>
      {m.source !== "tldv" ? (
        <KeyValue label="Join link">
          <InlineEdit label="Join link" value={m.join_url} emptyLabel="Add the link" readOnly={!canEdit || m.source === "google_calendar"} onSave={(next) => save({ meeting_url: next }, "Link saved")} />
        </KeyValue>
      ) : null}
      <KeyValue label="Account">
        <span className="flex items-center gap-1.5">
          {m.account ? (
            <Link to={`/accounts/${m.account.id}`} className="truncate text-accent hover:underline">
              {m.account.name}
            </Link>
          ) : (
            <span className="text-warning">None</span>
          )}
          {canEdit ? (
            <Button size="sm" variant="ghost" onClick={onLink} className="ml-auto h-6 px-1.5">
              Change
            </Button>
          ) : null}
        </span>
      </KeyValue>
      <KeyValue label="Deal">
        {m.deal ? (
          <Link to={`/deals/${m.deal.id}`} className="text-accent hover:underline">
            {m.deal.name}
            {stageLabel ? <span className="text-fg-muted"> · {stageLabel}</span> : null}
          </Link>
        ) : (
          <span className="text-warning">None</span>
        )}
      </KeyValue>
      <KeyValue label="Rep">{m.rep?.name ?? "Nobody yet"}</KeyValue>
      <KeyValue label="SDR">{m.sdr?.name ?? "—"}</KeyValue>
      <KeyValue label="Came from">
        {SOURCES[m.source ?? "manual"] ?? humanize(m.source)}
        {m.added_by ? <span className="text-fg-muted"> · {m.added_by.name}</span> : null}
        {m.added_at ? <span className="text-fg-subtle"> · {formatRelative(m.added_at, now)}</span> : null}
      </KeyValue>
      <KeyValue label="Brief email">{m.prep.sent_at ? `Sent ${formatRelative(m.prep.sent_at, now)}` : "Not sent yet"}</KeyValue>
      {m.manually_linked ? <p className="mt-2 text-xs text-fg-subtle">Linked by hand: calendar sync leaves the account and deal alone.</p> : null}
      {m.source === "google_calendar" ? <p className="mt-1 text-xs text-fg-subtle">The time, title and join link come from Google Calendar; change them there.</p> : null}
    </dl>
  );
}
