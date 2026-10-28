import { AlertTriangle, X } from "lucide-react";
import { useEffect, useState } from "react";

import { usePreviewSequence } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { formatDateTime } from "@/shared/lib/format";
import { Button, ErrorState, Input, Skeleton } from "@/shared/ui";
import { ProspectSearch, type Picked } from "./ProspectSearch";
import { KIND_ICON, KIND_LABEL, KIND_TINT } from "./stepCopy";

/** "See how it plays out": each step's day and time in their time zone, the words they'd get, and what would be skipped. */
export function PreviewPanel({ sequenceId, savedAt }: { sequenceId: string; savedAt: string }) {
  const [person, setPerson] = useState<Picked | null>(null);
  const [start, setStart] = useState("");
  const { mutate, data, error, isPending } = usePreviewSequence();
  const startAt = start ? new Date(start).toISOString() : null;

  // Again whenever the person, the start or the saved draft changes.
  useEffect(() => {
    mutate({ sequenceId, data: { prospect_id: person?.id ?? null, start_at: startAt, draft: true } });
  }, [mutate, sequenceId, person?.id, startAt, savedAt]);

  return (
    <div className="flex flex-col gap-4 px-4 py-4">
      <div className="flex flex-col gap-2">
        {person ? (
          <div className="flex items-center justify-between gap-2 rounded-md border border-line px-2.5 py-1.5 text-sm">
            <span className="truncate text-fg">{person.name}</span>
            <Button size="icon-sm" variant="ghost" aria-label="Use the example person instead" onClick={() => setPerson(null)}>
              <X />
            </Button>
          </div>
        ) : (
          <ProspectSearch onPick={setPerson} placeholder="Try it with a real prospect" />
        )}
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
          <p className="text-sm text-fg">
            For <span className="font-medium">{data.person}</span>, in {data.timezone.replace(/_/g, " ")} time:
          </p>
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
