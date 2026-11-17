import { Megaphone } from "lucide-react";
import { useEffect, useState } from "react";

import { Button, Card, CardHeader, Field, Input, Skeleton, toast } from "@/shared/ui";
import { useLinkMention, useMonthlyMentions, useSaveMentions, type MentionRowInput } from "./mentionsApi";

const thisMonth = () => new Date().toISOString().slice(0, 7);
const MAX_ROWS = 10;
const blank = (): MentionRowInput => ({ outlet: "", url: "" });

/** Analyst and press mentions have no feed yet: a Marketing person types the month's two counts and, if they like, up to 10 outlet and link rows. Marketing only; anyone else sees nothing. */
export function MentionsCard() {
  const [month, setMonth] = useState(thisMonth());
  const query = useMonthlyMentions(month);
  const save = useSaveMentions();
  const link = useLinkMention();
  const [counts, setCounts] = useState<{ analyst?: string; press?: string }>({});
  const [note, setNote] = useState<string | undefined>();
  const [rows, setRows] = useState<MentionRowInput[]>([blank()]);

  useEffect(() => {
    setCounts({});
    setNote(undefined);
    setRows([blank()]);
  }, [month, query.data?.month]);

  if (query.isError) return null; // the server refuses other roles (403): no card, not an error
  const shown = (kind: "analyst" | "press") => counts[kind] ?? (query.data?.counts.find((c) => c.kind === kind)?.value ?? "").toString();
  const count = (kind: "analyst" | "press") => query.data?.counts.find((c) => c.kind === kind);
  const filled = rows.filter((row) => row.outlet.trim() && row.url.trim());
  const dirty = counts.analyst !== undefined || counts.press !== undefined || filled.length > 0;

  const submit = async () => {
    const analyst = Number(shown("analyst") || 0);
    const press = Number(shown("press") || 0);
    if (![analyst, press].every((n) => Number.isInteger(n) && n >= 0)) {
      toast.error("Counts are whole numbers.");
      return;
    }
    try {
      const done = await save.mutateAsync({ month, analyst, press, note: note ?? query.data?.note ?? null, mentions: filled });
      toast.success(done.skipped_synced.length ? `Saved. ${done.skipped_synced.length} count already filled by a synced number.` : "Saved this month's mentions.");
    } catch {
      toast.error("Couldn't save. Check the links start with http and the month isn't in the future.");
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Megaphone aria-hidden className="size-4 text-fg-muted" /> Enter this month&apos;s mentions
          </span>
        }
        actions={<Input aria-label="Month" type="month" value={month} max={thisMonth()} onChange={(event) => event.target.value && setMonth(event.target.value)} className="w-40" />}
      />
      {query.isLoading ? (
        <Skeleton className="m-4 h-24" />
      ) : (
        <form
          className="flex flex-col gap-4 px-4 py-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div className="grid gap-3 md:grid-cols-3">
            {(["analyst", "press"] as const).map((kind) => (
              <div key={kind} className="flex flex-col gap-1">
                <Field label={kind === "analyst" ? "Analyst mentions" : "Press mentions"}>
                  <Input inputMode="numeric" disabled={count(kind)?.locked} value={shown(kind)} onChange={(event) => setCounts((was) => ({ ...was, [kind]: event.target.value }))} />
                </Field>
                {count(kind)?.locked ? (
                  <span className="text-xs text-fg-muted">From {count(kind)?.source}; typed numbers don&apos;t replace it.</span>
                ) : count(kind)?.entered_by ? (
                  <span className="text-xs text-fg-muted">Typed by {count(kind)?.entered_by}.</span>
                ) : null}
              </div>
            ))}
            <Field label="Note (optional)">
              <Input value={note ?? query.data?.note ?? ""} onChange={(event) => setNote(event.target.value)} />
            </Field>
          </div>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-medium text-fg">Mentions to list (optional, up to {MAX_ROWS})</legend>
            {query.data?.listed.map((m) => (
              <div key={m.id} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium">{m.outlet}</span>
                <a href={m.url} target="_blank" rel="noreferrer" className="break-all text-accent underline">
                  {m.url}
                </a>
                {m.target ? (
                  <span className="text-fg-muted">Linked to {m.target.name}</span>
                ) : (
                  m.suggested.map((s) => (
                    <Button key={s.id} size="sm" type="button" onClick={() => void link.mutateAsync({ id: m.id, targetId: s.id })}>
                      Link to {s.name}?
                    </Button>
                  ))
                )}
              </div>
            ))}
            {rows.map((row, index) => (
              <div key={index} className="grid gap-2 md:grid-cols-2">
                <Input aria-label={`Outlet ${index + 1}`} placeholder="Outlet" value={row.outlet} onChange={(event) => setRows((was) => was.map((r, i) => (i === index ? { ...r, outlet: event.target.value } : r)))} />
                <Input aria-label={`Link ${index + 1}`} placeholder="https://" value={row.url} onChange={(event) => setRows((was) => was.map((r, i) => (i === index ? { ...r, url: event.target.value } : r)))} />
              </div>
            ))}
            {rows.length + (query.data?.listed.length ?? 0) < MAX_ROWS ? (
              <div>
                <Button type="button" size="sm" onClick={() => setRows((was) => [...was, blank()])}>
                  Add another
                </Button>
              </div>
            ) : null}
          </fieldset>
          <div>
            <Button type="submit" variant="primary" size="sm" disabled={save.isPending || !dirty}>
              Save mentions
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
