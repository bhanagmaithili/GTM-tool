import { Star } from "lucide-react";
import { useEffect, useState } from "react";

import { Button, Card, CardHeader, Field, Input, Skeleton, toast } from "@/shared/ui";
import { useReviewNumbers, useSaveReviewNumbers } from "./reviewNumbersApi";

const thisMonth = () => new Date().toISOString().slice(0, 7);

/** Capterra, Gartner Peer Insights and G2 have no feed: a Marketing person types the month's count, rating and new reviews. Marketing roles and admins; anyone else sees nothing. */
export function ReviewNumbersCard() {
  const [month, setMonth] = useState(thisMonth());
  const query = useReviewNumbers(month);
  const save = useSaveReviewNumbers();
  const [draft, setDraft] = useState<Record<string, string>>({});

  useEffect(() => setDraft({}), [month, query.data]);

  if (query.isError) return null; // the server refuses other roles (403): no card, not an error
  const id = (site: string, field: string) => `${site}/${field}`;

  const submit = async () => {
    const entries = Object.entries(draft)
      .filter(([, text]) => text.trim() !== "" && !Number.isNaN(Number(text)))
      .map(([key, text]) => ({ site: key.split("/")[0], field: key.split("/")[1], value: Number(text) }));
    if (!entries.length) return;
    try {
      const done = await save.mutateAsync({ month, entries });
      toast.success(done.skipped_synced.length ? `Saved ${done.saved}. ${done.skipped_synced.length} already filled by a synced number.` : `Saved ${done.saved} number${done.saved === 1 ? "" : "s"}.`);
    } catch {
      toast.error("Couldn't save. Counts are whole numbers and a rating is out of 5.");
    }
  };

  return (
    <Card className="min-w-0">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Star aria-hidden className="size-4 text-fg-muted" /> Enter this month&apos;s numbers
          </span>
        }
        actions={
          <Input aria-label="Month" type="month" value={month} max={thisMonth()} onChange={(event) => event.target.value && setMonth(event.target.value)} className="w-40" />
        }
      />
      {query.isLoading ? (
        <Skeleton className="m-4 h-24" />
      ) : (
        <form
          className="grid gap-4 px-4 py-3 md:grid-cols-3"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          {query.data?.sites.map((site) => (
            <fieldset key={site.site} className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium text-fg">{site.name}</legend>
              {site.cells.map((cell) => (
                <div key={cell.field} className="flex flex-col gap-1">
                <Field label={cell.label}>
                  <Input
                    inputMode="decimal"
                    disabled={cell.locked}
                    value={draft[id(site.site, cell.field)] ?? (cell.value ?? "").toString()}
                    onChange={(event) => setDraft((was) => ({ ...was, [id(site.site, cell.field)]: event.target.value }))}
                  />
                </Field>
                {cell.locked ? <span className="text-xs text-fg-muted">From {cell.source}; typed numbers don&apos;t replace it.</span> : cell.entered_by ? <span className="text-xs text-fg-muted">Typed by {cell.entered_by}.</span> : null}
                </div>
              ))}
            </fieldset>
          ))}
          <div className="md:col-span-3">
            <Button type="submit" variant="primary" size="sm" disabled={save.isPending || !Object.values(draft).some((text) => text.trim() !== "")}>
              Save numbers
            </Button>
          </div>
        </form>
      )}
    </Card>
  );
}
