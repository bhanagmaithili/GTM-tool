import { AlertTriangle, Send, Sparkles, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import type { Preview, PreviewItem } from "@/shared/api/generated/model";
import { previewSequence, sendSequenceTestEmail, writeSequencePreview } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDateTime } from "@/shared/lib/format";
import { Button, ErrorState, Input, Select, Skeleton, toast } from "@/shared/ui";
import { ProspectSearch, type Picked } from "./ProspectSearch";
import { KIND_ICON, KIND_LABEL, KIND_TINT } from "./stepCopy";

const POLL_MS = 5_000;

/** What the writer wrote for this step and this person, or where it stands (Rakesh, 13 Nov: "show what is actually written for that prospect"). */
/** A step something is written in for each person: the whole of it, or the AI pieces in its own words. */
const writes = (item: PreviewItem) => item.drafted || (item.ai_pieces ?? 0) > 0;

function Written({ item, name, busy, blocked, left, onWrite, test }: { item: PreviewItem; name: string; busy: boolean; blocked: string | null; left: number; onWrite: () => void; test?: ReactNode }) {
  const written = item.written;
  const cant = blocked ?? (left <= 0 ? "You've used this hour's previews. Try again later." : null);
  const ask = (label: string) => (
    <Button size="xs" variant="secondary" disabled={busy || Boolean(cant)} title={cant ?? undefined} onClick={onWrite}>
      <Sparkles aria-hidden /> {label}
    </Button>
  );
  return (
    <div className="mt-1.5 flex flex-col gap-1.5" data-tour="preview-written">
      <p className="text-xs text-fg-muted">
        {item.drafted ? `The writer writes this step for each person.${item.goal ? ` Goal: ${item.goal}` : ""}` : "The parts in {{ai: …}} are written for each person. The rest goes exactly as above."}
      </p>
      {!written ? (
        <div>{ask(`Write it for ${name}`)}</div>
      ) : written.status === "writing" ? (
        <p role="status" className="text-sm text-fg-muted">
          Writing it for {name}… This takes up to a minute.
        </p>
      ) : written.status === "failed" ? (
        <>
          <p className="flex items-start gap-1.5 text-xs text-warning">
            <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
            {written.note ?? "The writer didn't write this one."}
          </p>
          {!item.drafted && written.body ? <p className="text-sm whitespace-pre-wrap text-fg-muted">{written.body}</p> : null}
          <div>{ask("Ask again")}</div>
        </>
      ) : (
        <>
          {written.subject ? <p className="text-sm font-medium text-fg">{written.subject}</p> : null}
          <p className="text-sm whitespace-pre-wrap text-fg">{written.body || "A connection request with no note."}</p>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-2xs text-fg-subtle">
              An example, written {formatDateTime(written.asked_at)}. {written.earlier ? "That was before this step was last saved: write it again to see it with your changes." : "The real draft is written nearer its day and can differ."}
            </span>
            <span className="flex flex-wrap gap-1.5">
              {test}
              {ask("Write again")}
            </span>
          </div>
        </>
      )}
    </div>
  );
}

/** "See how it plays out": each step's day and time in their time zone, the words they'd get, and what would be skipped. For a real prospect,
 * a step the writer writes can be written for them here: nobody is enrolled and nothing is sent. */
export function PreviewPanel({ sequenceId, savedAt }: { sequenceId: string; savedAt: string }) {
  const [person, setPerson] = useState<Picked | null>(null);
  const [start, setStart] = useState("");
  const [data, setData] = useState<Preview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [isPending, setPending] = useState(false);
  const [asking, setAsking] = useState(false);
  const startAt = start ? new Date(start).toISOString() : null;
  const personId = person?.id ?? null;
  // Coming back to the panel shows the last person previews were written for, with those previews, rather than a blank example (Rakesh, 14 Nov).
  // Once the rep has picked or cleared someone themself, it stays their choice.
  const [chose, setChose] = useState(false);
  const pick = (next: Picked | null) => {
    setChose(true);
    setPerson(next);
  };
  const recent = data?.recent ?? [];
  const latest = recent[0];
  useEffect(() => {
    if (!chose && !person && latest) setPerson({ id: latest.prospect_id, name: latest.name });
  }, [chose, person, latest]);

  // Again whenever the person, the start or the saved draft changes.
  useEffect(() => {
    let live = true;
    setPending(true);
    previewSequence(sequenceId, { prospect_id: personId, start_at: startAt, draft: true })
      .then((found) => {
        if (live) {
          setData(found);
          setError(null);
        }
      })
      .catch((failed: unknown) => live && setError(failed))
      .finally(() => live && setPending(false));
    return () => {
      live = false;
    };
  }, [sequenceId, personId, startAt, savedAt]);

  // While the writer is at work, look again every few seconds until it has answered.
  const writing = Boolean(data?.items.some((item) => item.written?.status === "writing"));
  useEffect(() => {
    if (!writing || !personId) return;
    const timer = window.setInterval(() => {
      previewSequence(sequenceId, { prospect_id: personId, start_at: startAt, draft: true })
        .then(setData)
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [writing, sequenceId, personId, startAt]);

  const write = async (numbers: number[] | null) => {
    if (!personId) return;
    setAsking(true);
    try {
      setData(await writeSequencePreview(sequenceId, { prospect_id: personId, numbers, draft: true }));
    } catch (failed) {
      toast.error(isApiError(failed) ? failed.message : "The writer couldn't be asked");
    } finally {
      setAsking(false);
    }
  };
  // Send test email (Rakesh, 13 Nov): the step as it reads for this prospect, to the rep's own address only. The server takes no recipient.
  const [testFrom, setTestFrom] = useState("");
  const [testing, setTesting] = useState<number | null>(null);
  const senders = data?.test_from ?? [];
  const sendTest = async (number: number) => {
    if (!personId) return;
    setTesting(number);
    try {
      const went = await sendSequenceTestEmail(sequenceId, { prospect_id: personId, number, from_inbox_id: senders.some((one) => one.inbox_id === testFrom) ? testFrom : null, draft: true });
      toast.success(went.sent > 1 ? "Test emails sent: A and B" : "Test email sent", { description: `To you, at ${went.to}, from ${went.sent_from}. Nothing went to the prospect.` });
    } catch (failed) {
      toast.error(isApiError(failed) ? failed.message : "The test didn't send");
    } finally {
      setTesting(null);
    }
  };
  const testButton = (number: number) =>
    senders.length ? (
      <Button size="xs" variant="secondary" loading={testing === number} disabled={testing !== null} onClick={() => void sendTest(number)}>
        <Send aria-hidden /> Send test email
      </Button>
    ) : null;
  const firstName = (data?.person ?? "them").split(" ")[0] || "them";
  const left = data?.writes_left ?? 0;
  const thin = data?.thin ?? [];
  const toWrite = data?.real ? data.items.filter((item) => writes(item) && !item.skipped && item.written?.status !== "writing") : [];

  return (
    <div className="flex flex-col gap-4 px-4 py-4">
      <div className="flex flex-col gap-2">
        {person ? (
          <div className="flex items-center justify-between gap-2 rounded-md border border-line px-2.5 py-1.5 text-sm">
            <span className="truncate text-fg">{person.name}</span>
            <Button size="icon-sm" variant="ghost" aria-label="Use the example person instead" onClick={() => pick(null)}>
              <X />
            </Button>
          </div>
        ) : (
          <ProspectSearch onPick={pick} placeholder="Try it with a real prospect" />
        )}
        {recent.length && (!person || recent.length > 1) ? (
          <div className="flex flex-wrap items-center gap-1 text-xs text-fg-muted" role="group" aria-label="Recent previews">
            <span className="mr-0.5">Recent previews:</span>
            {recent
              .filter((one) => one.prospect_id !== personId)
              .map((one) => (
                <button
                  key={one.prospect_id}
                  type="button"
                  title={`Written ${formatDateTime(one.asked_at)}`}
                  onClick={() => pick({ id: one.prospect_id, name: one.name })}
                  className="h-6 rounded-[5px] border border-line bg-surface px-1.5 text-xs text-fg-muted hover:border-accent hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {one.name}
                </button>
              ))}
          </div>
        ) : null}
        <label className="flex items-center gap-2 text-xs text-fg-muted">
          Starting
          <Input type="datetime-local" value={start} onChange={(event) => setStart(event.target.value)} className="h-7 w-auto" aria-label="When they're added" />
          {start ? null : <span>now</span>}
        </label>
      </div>
      {error ? (
        <ErrorState title="The preview didn't load" description={isApiError(error) ? error.message : undefined} />
      ) : !data ? (
        <Skeleton className="h-64" />
      ) : !data.items.length ? (
        <p className="text-sm text-fg-muted">Add a step to see how it plays out.</p>
      ) : (
        <>
          <p className="text-xs text-fg-muted">Preview as {data.signed_as}: that is who the words are signed by. It is the prospect's SDR or AE, never you.</p>
          {data.real && (data.items.some(writes) || senders.length) ? (
            <div className="flex flex-col gap-2 rounded-md border border-line px-3 py-2.5" data-tour="preview-write">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm text-fg">See what would really be written for {firstName}.</span>
                {data.items.some(writes) ? (
                  <Button size="sm" variant="primary" disabled={asking || !toWrite.length || Boolean(data.write_blocked) || left < toWrite.length} onClick={() => void write(null)}>
                    <Sparkles aria-hidden /> Write all
                  </Button>
                ) : null}
              </div>
              <p className="text-xs text-fg-muted">
                {data.write_blocked ?? `Nobody is added to the campaign and nothing is sent. ${left} left this hour.`}
              </p>
              {senders.length ? (
                <label className="flex flex-wrap items-center gap-2 text-xs text-fg-muted" data-tour="preview-test-from">
                  Test emails go to you, from
                  <Select aria-label="Send test emails from" className="h-7 w-auto max-w-full text-xs sm:text-xs" value={testFrom} onChange={(event) => setTestFrom(event.target.value)}>
                    {senders.map((one) => (
                      <option key={one.inbox_id ?? "own"} value={one.inbox_id ?? ""}>
                        {one.email} ({one.kind === "own" ? "your own email" : "outreach inbox"})
                      </option>
                    ))}
                  </Select>
                </label>
              ) : null}
              {thin.length ? (
                <ul className="flex flex-col gap-1 text-xs text-warning" aria-label="Little to write from">
                  {thin.map((note) => (
                    <li key={note} className="flex items-start gap-1.5">
                      <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
                      {note}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
          <ol className={cn("flex flex-col gap-2.5", isPending && "opacity-60")} aria-busy={isPending}>
            {data.items.map((item) => {
              const Icon = KIND_ICON[item.kind];
              return (
                <li key={item.number} className="rounded-md border border-line px-3 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-xs text-fg-muted">
                    <span className="flex items-center gap-1.5">
                      <span aria-hidden className={cn("grid size-5 place-items-center rounded [&_svg]:size-3", KIND_TINT[item.kind])}>
                        <Icon />
                      </span>
                      Step {item.number} · {KIND_LABEL[item.kind] ?? item.kind}
                    </span>
                    {item.skipped ? <span>Skipped</span> : item.local ? <span className="text-fg">{item.local} their time</span> : null}
                  </div>
                  {item.skipped ? <p className="mt-1 text-sm text-fg-muted">{item.skipped}</p> : null}
                  {item.subject ? <p className="mt-1.5 text-sm font-medium text-fg">{item.subject}</p> : null}
                  {item.body ? <p className="mt-1 line-clamp-[12] text-sm whitespace-pre-wrap text-fg">{item.body}</p> : null}
                  {writes(item) && !item.skipped ? (
                    data.real ? (
                      <Written item={item} name={firstName} busy={asking} blocked={data.write_blocked ?? null} left={left} onWrite={() => void write([item.number])} test={item.kind === "email" ? testButton(item.number) : null} />
                    ) : (
                      <p className="mt-1.5 text-xs text-fg-muted">
                        {item.drafted ? `The writer writes this step for each person.${item.goal ? ` Goal: ${item.goal}` : ""}` : "The parts in {{ai: …}} are written for each person."} Pick a real prospect to see what it would write.
                      </p>
                    )
                  ) : null}
                  {data.real && item.kind === "email" && !writes(item) && !item.skipped && item.body ? <div className="mt-1.5">{testButton(item.number)}</div> : null}
                  {item.missing.length ? (
                    <p className="mt-1.5 flex items-start gap-1.5 text-xs text-warning">
                      <AlertTriangle aria-hidden className="mt-px size-3.5 shrink-0" />
                      Blank for them: {item.missing.map((key) => key.replace(/_/g, " ")).join(", ")}. It would wait for you to fill it in.
                    </p>
                  ) : null}
                  {item.at && !item.skipped ? <p className="mt-1.5 text-2xs text-fg-subtle">{formatDateTime(item.at)} your time</p> : null}
                </li>
              );
            })}
          </ol>
          <p className="text-xs text-fg-muted">If they reply, book a meeting, bounce or opt out at any point, everything after that is cancelled.</p>
        </>
      )}
    </div>
  );
}
