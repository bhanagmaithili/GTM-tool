import { useSearchParams } from "react-router-dom";

import type { DealCard, DealOptions } from "@/shared/api/generated/model";
import { stepFrom } from "./dealTabs";
import { boardColumns, sortDeals } from "./stageOrder";
import type { DealSort } from "./useDealListState";

interface Shown {
  /** The deals on screen: the whole board, or the table's current page. */
  deals: DealCard[] | undefined;
  view: "board" | "table";
  options: DealOptions | undefined;
  onlyStages: string[];
  sort: DealSort;
}

/** Deal ids in the order the board (column by column) or the table shows them. */
function shownOrder({ deals, view, options, onlyStages, sort }: Shown): string[] {
  if (!deals) return [];
  if (view === "table") return sortDeals(deals, sort, options).map((deal) => deal.id);
  const byStage = new Map<string, string[]>();
  for (const deal of deals) {
    const ids = byStage.get(deal.stage) ?? [];
    ids.push(deal.id);
    byStage.set(deal.stage, ids);
  }
  return boardColumns(options, deals, onlyStages).flatMap((column) => byStage.get(column.id) ?? []);
}

/** The deal open in the pipeline's side panel (?deal=), and stepping through deals in the order they're shown. */
export function useDealPeek(shown: Shown) {
  const [params, setParams] = useSearchParams();
  const peekId = params.get("deal");
  const order = shownOrder(shown);

  // Opening from a closed panel is a step Back undoes; moving between deals isn't.
  const show = (id: string | null, replace: boolean) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (id) next.set("deal", id);
        else next.delete("deal");
        return next;
      },
      { replace },
    );
  const step = (offset: 1 | -1) => {
    const next = peekId ? stepFrom(order, peekId, offset) : null;
    if (!next) return;
    show(next, true);
    document.querySelector(`[data-deal-id="${CSS.escape(next)}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  };
  const index = peekId ? order.indexOf(peekId) : -1;
  const rest = new URLSearchParams(params);
  rest.delete("deal");
  const query = rest.toString();

  return {
    peekId,
    open: (id: string) => show(id, Boolean(peekId)),
    close: () => show(null, true),
    step,
    position: index >= 0 ? { index, total: order.length } : null,
    /** The pipeline's address with its filters, without the open deal. */
    pipeline: `/deals${query ? `?${query}` : ""}`,
  };
}
