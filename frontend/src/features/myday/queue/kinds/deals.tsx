import { ArrowRightLeft, Briefcase, ClipboardCheck } from "lucide-react";

import { formatDay, formatRelative } from "@/shared/lib/format";
import { Button, MenuItem, Tooltip } from "@/shared/ui";
import { dealReason } from "../dealRows";
import type { DealRow, ItemOf } from "../types";
import { CloseDateButton, NextStepButton } from "./DealInputs";
import { dealHref } from "./rowText";
import { MenuLink, PrimaryLink, type RowContext, type RowParts } from "./shared";

const mark = <Briefcase />;

function dealRowParts(kind: "deal_move" | "cooling", row: DealRow): RowParts {
  const reason = dealReason(row);
  const line = row.nextAction ? `Next: ${row.nextAction}` : reason.text;
  const needsStep = kind === "deal_move" && !row.nextStep;
  return {
    kind,
    mark,
    title: row.name,
    href: dealHref(row.id),
    subtitle: reason.others.length && line ? <Tooltip content={reason.others.join(" · ")}><span>{line}</span></Tooltip> : line,
    tag: reason.tag,
    primary: (ink) =>
      needsStep ? (
        <NextStepButton dealId={row.id} dealName={row.name} ink={ink} />
      ) : (
        <PrimaryLink to={dealHref(row.id)} ink={ink}>
          Open
        </PrimaryLink>
      ),
    menu: needsStep ? <MenuLink to={dealHref(row.id)}>Open deal</MenuLink> : undefined,
    label: [row.name, reason.tag?.label ?? reason.text].filter(Boolean).join(", "),
  };
}

function closeDateParts(item: ItemOf<"close_date">, ctx: RowContext): RowParts {
  const deal = item.source;
  const was = deal.close_date ? `close date was ${formatDay(deal.close_date)}` : "no close date";
  return {
    kind: "close_date",
    mark,
    title: `${deal.name} · ${was}`,
    href: dealHref(deal.id),
    subtitle: [deal.stage_label, deal.account?.name].filter(Boolean).join(" · "),
    primary: (ink) => <CloseDateButton deal={deal} ink={ink} />,
    menu: (
      <>
        {deal.close_date ? <MenuItem onSelect={() => ctx.clearCloseDate(deal)}>Clear it</MenuItem> : null}
        <MenuItem onSelect={ctx.skipCloseDatesThisWeek}>Not this week</MenuItem>
        <MenuLink to={dealHref(deal.id)}>Open deal</MenuLink>
      </>
    ),
    label: `${deal.name}, ${was}`,
  };
}

function meddpiccParts(item: ItemOf<"meddpicc">, ctx: RowContext): RowParts {
  const row = item.source;
  const href = `/deals/${row.deal_id}?tab=meddpicc&pending=1`;
  const more = row.gaps.length > 3 ? ` +${row.gaps.length - 3}` : "";
  const title = `${row.deal_name} · MEDDPICC pending`;
  return {
    kind: "meddpicc",
    mark: <ClipboardCheck />,
    title,
    href,
    subtitle: `${row.happened} ${formatRelative(row.at, ctx.now)} · ${row.gaps.slice(0, 3).join("; ")}${more}`,
    primary: (ink) => (
      <PrimaryLink to={href} ink={ink}>
        Update
      </PrimaryLink>
    ),
    label: `${title}, ${row.happened}`,
  };
}

/** The demo was held and the deal's still in Demo scheduled: Move opens the usual stage move, MEDDPICC check and all. */
function moveAskParts(item: ItemOf<"move_ask">, ctx: RowContext): RowParts {
  const row = item.source;
  const title = `Move ${row.deal_name} to ${row.to_stage_label}?`;
  return {
    kind: "move_ask",
    mark: <ArrowRightLeft />,
    title,
    href: dealHref(row.deal_id),
    subtitle: `Demo held ${formatDay(row.held_at)} · still in ${row.stage_label}`,
    primary: (ink) => (
      <Button size="sm" variant={ink} onClick={() => ctx.openMove(row.deal_id, row.to_stage)} data-tour="myday-move-ask">
        Move
      </Button>
    ),
    menu: (
      <>
        <MenuItem onSelect={() => ctx.skipMoveAsk(row.meeting_id)}>Not yet</MenuItem>
        <MenuLink to={dealHref(row.deal_id)}>Open deal</MenuLink>
      </>
    ),
    label: title,
  };
}

export function dealParts(item: ItemOf<"deal_move" | "cooling" | "close_date" | "meddpicc" | "move_ask">, ctx: RowContext): RowParts {
  if (item.kind === "meddpicc") return meddpiccParts(item, ctx);
  if (item.kind === "move_ask") return moveAskParts(item, ctx);
  return item.kind === "close_date" ? closeDateParts(item, ctx) : dealRowParts(item.kind, item.source);
}
