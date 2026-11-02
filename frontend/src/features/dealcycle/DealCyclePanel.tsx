import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";

import { getGetDealCycleQueryKey, refreshDealCycle, useGetDealCycle } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { DealCycleView, DealOptions } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { formatDateTime, formatRelative } from "@/shared/lib/format";
import { Button, Card, CardBody, ErrorState, Skeleton, toast } from "@/shared/ui";
import { AssessmentCard, CommitmentsCard, DecisionCard, Head, LossReviewCard, UpdatesCard } from "./DealCycleCards";
import { NEXT_ACTION_LABEL, noteSections } from "./dealNote";
import { NotesDialog } from "./NotesDialog";

const NOTES_WORDS: Record<string, string> = { waiting: "Waiting for notes", missing: "No notes found", found: "Notes on the deal", pasted: "Notes added by hand", no_show: "Didn't happen", skipped: "Cancelled" };

function text(value: unknown): string | null {
  if (typeof value === "string") return value || null;
  if (Array.isArray(value)) return value.map(String).join(", ") || null;
  return value ? JSON.stringify(value) : null;
}

function NoteCard({ view, stages, onRefresh, refreshing }: { view: DealCycleView; stages?: DealOptions["stages"]; onRefresh: () => void; refreshing: boolean }) {
  const { sections, nextAction } = noteSections(view.note, stages);
  return (
    <Card data-tour="deal-note">
      <Head
        title="Deal note"
        description={view.note_at ? `Rewritten ${formatRelative(view.note_at)}` : "Written after the first meeting or reply."}
        actions={
          view.can_refresh ? (
            <Button size="sm" disabled={refreshing || view.refreshing || !view.studio_ready} data-tour="deal-refresh" onClick={onRefresh}>
              <RefreshCw aria-hidden className="size-3.5" /> {view.refreshing ? "Refreshing…" : "Refresh deal"}
            </Button>
          ) : null
        }
      />
      <CardBody className="flex flex-col gap-3 text-sm">
        {sections.map((section) => (
          <div key={section.key}>
            <h4 className="font-medium text-fg">{section.label}</h4>
            <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-fg-muted">
              {section.points.map((point) => (
                <li key={point} className="break-words">
                  {point}
                </li>
              ))}
            </ul>
          </div>
        ))}
        {nextAction ? (
          <div className="rounded-md bg-surface-overlay px-3 py-2">
            <h4 className="font-medium text-fg">{NEXT_ACTION_LABEL}</h4>
            <p className="mt-0.5 break-words text-fg">{nextAction}</p>
          </div>
        ) : null}
        {view.watch_flags.length ? (
          <ul className="list-disc pl-5 text-xs text-fg-muted" data-tour="deal-flags">
            {view.watch_flags.map((flag) => (
              <li key={flag} className="break-words">
                {flag}
              </li>
            ))}
          </ul>
        ) : null}
        {!view.studio_ready ? <p className="text-xs text-fg-muted">The deal_cycle slot has no webhook yet, so nothing's written until an admin adds it in Settings → Agents & Workflows.</p> : null}
      </CardBody>
    </Card>
  );
}

/** What the agent flagged on its last runs. Only the Intent agent's alerts blink. */
function FlaggedCard({ view }: { view: DealCycleView }) {
  const flags = view.alerts
    .map((item) => ({ line: text(item.text ?? item.title ?? item.message ?? item.summary ?? item), at: typeof item.at === "string" ? item.at : null }))
    .filter((flag) => flag.line);
  if (!flags.length) return null;
  // What the last run raised is what's current. Anything older stays a click away. Flags from before runs were stamped are current until a run replaces them.
  const latest = flags.reduce<string | null>((newest, flag) => (flag.at && (!newest || flag.at > newest) ? flag.at : newest), null);
  const current = flags.filter((flag) => flag.at === latest);
  const earlier = flags.filter((flag) => flag.at !== latest);
  return (
    <Card>
      <Head title="Flagged by the deal assistant" description={latest ? `From the last run, ${formatRelative(latest)}` : undefined} />
      <ul className="divide-y divide-line-subtle text-sm">
        {current.map((flag, index) => (
          <li key={`${flag.line}-${index}`} className="break-words px-4 py-2.5 text-fg-muted">
            {flag.line}
          </li>
        ))}
      </ul>
      {earlier.length ? (
        <details className="border-t border-line-subtle px-4 py-2.5 text-sm">
          <summary className="cursor-pointer font-medium text-fg">Earlier flags ({earlier.length})</summary>
          <ul className="mt-2 flex flex-col gap-2 text-fg-muted">
            {earlier.map((flag, index) => (
              <li key={`${flag.line}-${index}`} className="break-words">
                {flag.line}
                {flag.at ? <span className="text-xs text-fg-subtle"> · {formatRelative(flag.at)}</span> : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Card>
  );
}

function attendeeLine(person: Record<string, unknown>) {
  const who = [person.name, person.title].filter((part) => typeof part === "string" && part).join(", ");
  return [who, typeof person.why === "string" ? person.why : ""].filter(Boolean).join(": ");
}

function BriefCard({ view }: { view: DealCycleView }) {
  if (!view.brief && !view.highlights) return null;
  const attendees = (view.attendees ?? []).map(attendeeLine).filter(Boolean);
  return (
    <Card data-tour="deal-brief">
      <Head title="Brief" description={view.brief_at ? `Updated ${formatRelative(view.brief_at)}` : undefined} />
      <CardBody className="flex flex-col gap-2 text-sm">
        {view.highlights ? <p className="whitespace-pre-wrap break-words rounded-md bg-surface-overlay px-3 py-2 text-fg">{view.highlights}</p> : null}
        {attendees.length ? (
          <ul aria-label="Who's joining" className="flex flex-col gap-1 text-xs text-fg-muted">
            {attendees.map((line) => (
              <li key={line} className="break-words">
                {line}
              </li>
            ))}
          </ul>
        ) : null}
        {view.brief ? (
          <details>
            <summary className="cursor-pointer font-medium text-fg">The full brief</summary>
            <p className="mt-2 whitespace-pre-wrap break-words text-fg-muted">{view.brief}</p>
          </details>
        ) : null}
      </CardBody>
    </Card>
  );
}

function MeetingsCard({ view, onChanged }: { view: DealCycleView; onChanged: () => void }) {
  const [adding, setAdding] = useState<{ id: string; title: string } | null>(null);
  if (!view.meetings.length) return null;
  return (
    <Card>
      <Head title="Meetings" />
      <ul className="divide-y divide-line-subtle text-sm">
        {view.meetings.map((meeting) => (
          <li key={meeting.meeting_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
            <span className="min-w-0 flex-1 basis-56">
              <span className="block break-words text-fg">{meeting.title ?? "Meeting"}</span>
              <span className="block text-xs text-fg-muted">
                {formatDateTime(meeting.scheduled_at)}, {NOTES_WORDS[meeting.notes_state] ?? meeting.notes_state}
              </span>
            </span>
            {meeting.notes_url ? (
              <a href={meeting.notes_url} target="_blank" rel="noreferrer" className="text-xs text-accent hover:underline">
                Open the notes
              </a>
            ) : null}
            {meeting.can_add_notes ? (
              <Button size="sm" data-tour="meeting-add-notes" onClick={() => setAdding({ id: meeting.meeting_id, title: meeting.title ?? "this meeting" })}>
                Add notes
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      {adding ? <NotesDialog meetingId={adding.id} title={adding.title} onClose={() => setAdding(null)} onDone={onChanged} /> : null}
    </Card>
  );
}

/** The deal page's Deal cycle tab: the agent's read, and what's waiting on the AE (spec 33.3 to 33.6). */
export function DealCyclePanel({ dealId, stages }: { dealId: string; stages?: DealOptions["stages"] }) {
  const queryClient = useQueryClient();
  const query = useGetDealCycle(dealId);
  const [refreshing, setRefreshing] = useState(false);
  const changed = () => void queryClient.invalidateQueries({ queryKey: getGetDealCycleQueryKey(dealId) });
  const refresh = async () => {
    setRefreshing(true);
    try {
      await refreshDealCycle(dealId);
      toast.success("A run's going. It'll be back in a few minutes.");
      changed();
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't start");
    } finally {
      setRefreshing(false);
    }
  };
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.error || !query.data) return <ErrorState title="The deal cycle didn't load" />;
  const view = query.data;
  return (
    <div className="flex flex-col gap-4">
      <DecisionCard view={view} onChanged={changed} />
      <LossReviewCard view={view} onChanged={changed} />
      <NoteCard view={view} stages={stages} refreshing={refreshing} onRefresh={() => void refresh()} />
      <FlaggedCard view={view} />
      <UpdatesCard view={view} onChanged={changed} />
      <CommitmentsCard view={view} onChanged={changed} />
      <BriefCard view={view} />
      <MeetingsCard view={view} onChanged={changed} />
      <AssessmentCard view={view} />
    </div>
  );
}
