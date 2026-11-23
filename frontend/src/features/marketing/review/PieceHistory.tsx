import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { stamp } from "./utcTime";
import { decodeComment } from "./commentBody";
import { EVENT_TEXT } from "./pieces";

/** The piece's history, newest first: a name on every line (a person, or for a system entry the sequence's name) and the time in the reader's own zone with the zone shown (IST in India). */
export function PieceHistory({ events }: { events: ContentPieceDetail["events"] }) {
  return (
    <section aria-label="History">
      <h3 className="mb-2 text-sm font-medium">History</h3>
      <ol className="flex flex-col gap-2">
        {events
          .slice()
          .reverse()
          .map((event) => {
            const said = event.kind === "comment" ? decodeComment(event.body) : null; // a comment is shown as its words (and the passage it is on), never as the stored JSON
            return (
            <li key={event.id} className="text-sm">
              <span className="font-medium">{event.by_label || event.by?.name || "The CRM"}</span> {EVENT_TEXT[event.kind] ?? event.kind}
              <span className="text-fg-muted"> · {stamp(event.created_at)}</span>
              {said?.quote ? <p className="mt-0.5 break-words text-fg-muted">on “{said.quote}”</p> : null}
              {(said ? said.text : event.body) ? <p className="mt-0.5 whitespace-pre-wrap text-fg-muted">{said ? said.text : event.body}</p> : null}
            </li>
            );
          })}
      </ol>
    </section>
  );
}
