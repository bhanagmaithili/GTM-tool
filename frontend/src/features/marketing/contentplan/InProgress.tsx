import { Link } from "react-router-dom";

import { EmptyState, Tag } from "@/shared/ui";
import { formatDate } from "@/shared/lib/format";
import type { ProgressItem, SlotItem } from "./planApi";

/** Under a started slot's piece: who started it, who has it now and what happens next, read from the piece itself. */
export function SlotWho({ item }: { item: SlotItem }) {
  if (!item.piece_id || !(item.started_by || item.piece_owner || item.next_action)) return null;
  return (
    <span className="mt-1 block max-w-[14rem] text-xs text-fg-muted">
      {item.started_by ? <span className="block">Started by {item.started_by}</span> : null}
      {item.piece_owner ? <span className="block">With {item.piece_owner}</span> : null}
      {item.next_action ? <span className="block">Next: {item.next_action}</span> : null}
    </span>
  );
}

/** Open pieces no slot made (made in Pieces, Studio or a channel's own page), so Plan shows everything in progress with its owner, stage and next step. */
export function InProgressElsewhere({ items }: { items: ProgressItem[] }) {
  return (
    <section aria-label="In progress elsewhere">
      <h2 className="mb-1 text-sm font-semibold">
        In progress elsewhere <span className="font-normal text-fg-muted">({items.length})</span>
      </h2>
      <p className="mb-2 text-xs text-fg-muted">Open pieces that were not made from a Plan slot, so nothing in progress is missing here.</p>
      {!items.length ? (
        <EmptyState title="Nothing else is in progress." />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                <th className="py-2 pr-3 font-medium">Piece</th>
                <th className="py-2 pr-3 font-medium">Channel</th>
                <th className="py-2 pr-3 font-medium">Started by</th>
                <th className="py-2 pr-3 font-medium">Owner</th>
                <th className="py-2 pr-3 font-medium">Stage</th>
                <th className="py-2 pr-3 font-medium">Next action</th>
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.piece_id} className="border-t border-line">
                  <td className="py-2 pr-3"><Link className="underline" to={`/marketing/pieces/${p.piece_id}`}>{p.title}</Link><span className="block text-xs text-fg-muted">Changed {formatDate(p.updated_at)}</span></td>
                  <td className="py-2 pr-3">{p.channel ?? "No channel"}</td>
                  <td className="py-2 pr-3 text-fg-muted">{p.started_by ?? "Not recorded"}</td>
                  <td className="py-2 pr-3">{p.owner ?? "No one"}</td>
                  <td className="py-2 pr-3"><Tag color={p.status === "approved" ? "green" : p.status === "in_review" ? "blue" : p.status === "sent_back" ? "amber" : "gray"}>{p.stage}</Tag></td>
                  <td className="py-2 pr-3 text-fg-muted">{p.next_action ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
