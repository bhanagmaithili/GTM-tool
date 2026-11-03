import type { DealCard } from "@/shared/api/generated/model";
import { Tag, Tooltip } from "@/shared/ui";

/** A deal whose MEDDPICC is behind what its stage asks, and one with a move waiting on the Head of Sales. */
export function MeddpiccTags({ deal }: { deal: Pick<DealCard, "meddpicc_pending" | "waiting_on_head_of_sales"> }) {
  const pending = deal.meddpicc_pending ?? [];
  return (
    <>
      {pending.length ? (
        <Tooltip content={<span className="whitespace-pre-line">{`MEDDPICC pending:\n${pending.join("\n")}`}</span>}>
          <span>
            <Tag color="amber">MEDDPICC</Tag>
          </span>
        </Tooltip>
      ) : null}
      {deal.waiting_on_head_of_sales ? (
        <Tooltip content="A move is waiting on the Head of Sales.">
          <span>
            <Tag color="purple">Waiting on Head of Sales</Tag>
          </span>
        </Tooltip>
      ) : null}
    </>
  );
}
