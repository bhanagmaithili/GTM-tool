import { useEffect, useState } from "react";

import type { MovePreview } from "@/shared/api/generated/model";
import { formatNumber } from "@/shared/lib/format";
import { Button, Dialog, Field } from "@/shared/ui";

/** The confirmation before an account moves to the other side: what moves, what stops, what stays, and the motion it takes there. */
export function MoveDialog({ moving, onClose, onConfirm }: { moving: { aeId: string; previews: MovePreview[] } | null; onClose: () => void; onConfirm: (motion: string) => void }) {
  const first = moving?.previews[0];
  const [motion, setMotion] = useState("");
  useEffect(() => setMotion(first?.default_motion ?? ""), [first?.default_motion, first?.id]);
  const toSales = first?.to_side === "sales";
  return (
    <Dialog
      open={moving !== null}
      onOpenChange={(next) => !next && onClose()}
      title={toSales ? "Move to Sales?" : "Move to Partnerships?"}
      description="An account lives on one side only. Nothing moves until you confirm."
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" onClick={() => onConfirm(motion || first?.default_motion || "")}>
            {toSales ? "Move to Sales" : "Move to Partnerships"}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm text-fg">
        {moving?.previews.map((preview) => (
          <div key={preview.id} className="flex flex-col gap-1">
            <p className="font-medium">{preview.message}</p>
            <p className="text-fg-muted">
              Moves: the account and {plural2(preview.people, "person", "people")}. Stops, not deleted: {plural2(preview.open_campaigns, "open campaign")} and {plural2(preview.open_drafts, "draft")}.
            </p>
            {preview.open_deals.length ? (
              <p className="text-fg-muted">
                Open deals stay where they are: {preview.open_deals.map((deal) => `${deal.name} (${deal.stage}, ${deal.side === "partner" ? "Partnerships" : "Sales"})`).join(", ")}.
              </p>
            ) : null}
          </div>
        ))}
        <Field label={toSales ? "Sales motion" : "Partnerships motion"}>
          <select className="h-8 rounded-md border border-line bg-surface px-2 text-sm" value={motion} onChange={(event) => setMotion(event.target.value)}>
            {(first?.motions ?? []).map((value) => (
              <option key={value} value={value}>
                {value}
                {value === first?.default_motion ? " (default)" : ""}
              </option>
            ))}
          </select>
        </Field>
      </div>
    </Dialog>
  );
}

function plural2(count: number, one: string, many = `${one}s`): string {
  return `${formatNumber(count)} ${count === 1 ? one : many}`;
}
