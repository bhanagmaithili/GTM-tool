import { useGetContentPieceMeasure } from "@/shared/api/generated/content/content";
import type { MeasureMetric, MeasureSite } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { Skeleton } from "@/shared/ui";

const RATES = ["ctr", "engagement_rate"];

function show(metric: string, value: string): string {
  const n = Number(value);
  if (Number.isNaN(n)) return value;
  const text = n.toLocaleString("en-US", { maximumFractionDigits: metric === "position" ? 1 : 2 });
  return RATES.includes(metric) ? `${text}%` : text;
}

function Row({ m }: { m: MeasureMetric }) {
  return (
    <li className="flex items-baseline justify-between gap-3 text-sm">
      <span>{m.label}</span>
      {m.value == null ? <span className="text-fg-muted">{m.note ?? "No data yet"}</span> : <span className="font-medium tabular-nums">{show(m.metric, m.value)}</span>}
    </li>
  );
}

function Site({ s }: { s: MeasureSite }) {
  return (
    <li className="flex flex-col gap-0.5 text-sm">
      <div className="flex items-baseline justify-between gap-3">
        <span>{s.label}</span>
        {s.value == null ? <span className="text-fg-muted">{s.note ?? "No data yet"}</span> : <span className="tabular-nums">{show("site", s.value)}</span>}
      </div>
      {s.value != null ? (
        <span className="text-xs text-fg-muted">
          {s.as_of ? `as of ${formatDate(s.as_of)}` : null}
          {s.target != null ? ` · target ${show("site", s.target)}` : null}
          {s.piece_share != null ? ` · this piece is ${show("share", s.piece_share)}% of it` : null}
        </span>
      ) : null}
    </li>
  );
}

/** What a posted piece has earned so far (read only): numbers uploaded for its asset, and the site totals beside them. A number nobody uploaded says so; it is never shown as zero. */
export function MeasureCard({ pieceId, how }: { pieceId: string; how?: string | null }) {
  const card = useGetContentPieceMeasure(pieceId, { query: { enabled: how !== "no_link" && how !== "brevo" } });
  if (how === "no_link") return <MeasureNote text="Measure not started: no link. It starts once a public link is on the piece." />;
  if (how === "brevo") return <MeasureNote text="Sent from Brevo: the 14-day measure counts from the send date. Brevo numbers are not read into the CRM yet, so there are no numbers here." />;
  if (card.isLoading) return <Skeleton className="h-24" />;
  if (card.error || !card.data) return null;
  const d = card.data;
  return (
    <section aria-label="Measure" className="flex flex-col gap-2 rounded-md border border-border p-3">
      <h3 className="text-sm font-medium">Measure</h3>
      {d.state !== "ready" ? <p className="text-sm text-fg-muted">{d.message}</p> : null}
      {d.state === "ready" ? (
        <>
          <p className="text-xs text-fg-muted">
            {d.source} · from {d.window_from ? formatDate(d.window_from) : "the week it was posted"}
          </p>
          <ul className="flex flex-col gap-1">{(d.metrics ?? []).map((m) => <Row key={m.metric} m={m} />)}</ul>
          {(d.site ?? []).length ? (
            <>
              <h4 className="mt-1 text-xs font-medium uppercase tracking-wide text-fg-muted">Site totals, for context</h4>
              <ul className="flex flex-col gap-1.5">{(d.site ?? []).map((s) => <Site key={s.key} s={s} />)}</ul>
            </>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function MeasureNote({ text }: { text: string }) {
  return (
    <section aria-label="Measure" className="flex flex-col gap-2 rounded-md border border-border p-3">
      <h3 className="text-sm font-medium">Measure</h3>
      <p className="text-sm text-fg-muted">{text}</p>
    </section>
  );
}
