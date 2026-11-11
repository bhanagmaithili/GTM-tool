import { useQueryClient } from "@tanstack/react-query";
import { Target } from "lucide-react";
import { useState } from "react";

import type { FirstMeeting, QualificationInOutcome } from "@/shared/api/generated/model";
import { getFirstMeetingQueryKey, useFirstMeeting, useMarkFirstMeeting } from "@/shared/api/generated/plan/plan";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDate, formatDay } from "@/shared/lib/format";
import { Button, Tag, Textarea, toast } from "@/shared/ui";
import { CHECKS } from "./qualifyChecks";
import { STATUS } from "./planFormat";

function Decided({ first, onChange, canDecide }: { first: FirstMeeting; onChange: () => void; canDecide: boolean }) {
  const q = first.qualification;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <Tag color={STATUS[first.status].color} dot>
        {STATUS[first.status].label}
      </Tag>
      {first.motion ? <Tag color="blue">{first.motion}</Tag> : null}
      <span className="text-fg-muted">
        {first.counted ? `${first.points} point${first.points === 1 ? "" : "s"} for ${first.sdr?.name ?? "the SDR"}` : "Earns no points"}
        {q?.decided_by ? ` · marked by ${q.decided_by.name}, ${formatDate(q.decided_at)}` : ""}
      </span>
      {q?.note ? <p className="w-full text-xs text-fg-muted">{q.note}</p> : null}
      {canDecide ? (
        <Button size="sm" variant="ghost" onClick={onChange}>
          Change
        </Button>
      ) : null}
    </div>
  );
}

/**
 * On a held first meeting: the AE marks it qualified (with the account's motion and the plan's five checks), not qualified,
 * or a no-show. `onSaved` runs after a mark is saved (My day takes the meeting off its list).
 */
export function QualifyMeeting({ meetingId, onSaved }: { meetingId: string; onSaved?: () => void }) {
  const queryClient = useQueryClient();
  const detail = useFirstMeeting(meetingId);
  const mark = useMarkFirstMeeting();
  const [editing, setEditing] = useState(false);
  const [motion, setMotion] = useState<string | null>(null);
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [note, setNote] = useState("");
  const d = detail.data;
  const first = d?.first_meeting;
  if (!d || !first) return null;
  const decided = first.qualification !== null && first.qualification !== undefined;
  const open = d.can_decide && (editing || (!decided && first.status === "waiting"));
  const suggested = !first.motion ? (d.suggested_motion ?? null) : null;
  const chosen = motion ?? first.motion ?? suggested;
  const ticked = (key: string) => checks[key] ?? (key === "vp_attended" ? Boolean(d.vp_attended_hint) : false);
  const allTicked = CHECKS.every((c) => ticked(c.key));

  const save = (outcome: QualificationInOutcome) =>
    mark.mutate(
      { meetingId, data: { outcome, motion: outcome === "qualified" ? chosen : null, checks: Object.fromEntries(CHECKS.map((c) => [c.key, ticked(c.key)])), note: note || null } },
      {
        onSuccess: (result) => {
          setEditing(false);
          toast.success(result.counted ? `Qualified: ${result.points} point${result.points === 1 ? "" : "s"} for ${result.sdr?.name ?? "the SDR"}` : "Saved");
          void queryClient.invalidateQueries({ queryKey: getFirstMeetingQueryKey(meetingId) });
          void queryClient.invalidateQueries({ predicate: (query) => String(query.queryKey[0]).startsWith("/api/v2/plan") });
          onSaved?.();
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't save that"),
      },
    );

  return (
    <section aria-label="Sales plan" className="flex flex-col gap-3 rounded-lg border border-line bg-surface-raised p-4">
      <header className="flex flex-wrap items-center gap-2">
        <Target aria-hidden className="size-4 text-fg-muted" />
        <h3 className="text-sm font-semibold text-fg">First meeting for the sales plan</h3>
        {first.status === "waiting" ? (
          <span className="text-xs text-fg-muted">
            Mark it by {formatDay(first.due)}; after {formatDay(first.cutoff)} it earns nothing.
          </span>
        ) : null}
      </header>
      {!open ? (
        <Decided first={first} canDecide={d.can_decide} onChange={() => setEditing(true)} />
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-fg-muted">Motion</span>
            {suggested && motion === null ? <span className="text-xs text-fg-subtle">{suggested} suggested from the ICP check: confirm or change it</span> : null}
            {d.motions.map((m) => (
              <button
                key={m.key}
                type="button"
                aria-pressed={chosen === m.key}
                onClick={() => setMotion(m.key)}
                className={cn("rounded-md border px-2.5 py-1 text-sm", chosen === m.key ? "border-accent bg-accent-soft text-fg" : "border-line text-fg-muted hover:bg-surface")}
              >
                {m.label} · {m.points} pt{m.points === 1 ? "" : "s"}
              </button>
            ))}
          </div>
          <fieldset className="grid gap-1.5 sm:grid-cols-2">
            <legend className="mb-1 text-sm text-fg-muted">To count as qualified, all five must be true</legend>
            {CHECKS.map((c) => (
              <label key={c.key} className="flex items-start gap-2 text-sm text-fg">
                <input type="checkbox" className="mt-0.5 size-3.5 accent-accent" checked={ticked(c.key)} onChange={(e) => setChecks({ ...checks, [c.key]: e.target.checked })} />
                {c.label}
              </label>
            ))}
          </fieldset>
          <Textarea aria-label="Note" placeholder="Who attended, the pain, the timeline (optional)" value={note} onChange={(e) => setNote(e.target.value)} rows={2} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" disabled={!chosen || !allTicked} loading={mark.isPending} onClick={() => save("qualified")}>
              Qualified
            </Button>
            <Button size="sm" onClick={() => save("not_qualified")} disabled={mark.isPending}>
              Not qualified
            </Button>
            <Button size="sm" variant="ghost" onClick={() => save("no_show")} disabled={mark.isPending}>
              No-show
            </Button>
            {editing ? (
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            ) : null}
          </div>
        </div>
      )}
    </section>
  );
}
