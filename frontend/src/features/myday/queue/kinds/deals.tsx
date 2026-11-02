import { Briefcase, ClipboardCheck } from "lucide-react";

import { formatDay, formatRelative } from "@/shared/lib/format";
import { MenuItem, Tooltip } from "@/shared/ui";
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
  const href = `/deals/${row.deal_id}?tab=meddpicc`;
  const more = row.gaps.length > 3 ? ` +${row.gaps.length - 3}` : "";
  const title = `${row.deal_name} · Update MEDDPICC`;
  return {
    kind: "meddpicc",
    mark: <ClipboardCheck />,
    title,
    href,
    subtitle: `${row.happened} ${formatRelative(row.at, ctx.now)} · Still open: ${row.gaps.slice(0, 3).join(", ")}${more}`,
    primary: (ink) => (
      <PrimaryLink to={href} ink={ink}>
        Update
      </PrimaryLink>
    ),
    menu: <MenuItem onSelect={() => ctx.meddpiccReviewed(row.deal_id)}>Nothing new</MenuItem>,
    label: `${title}, ${row.happened}`,
  };
}

export function dealParts(item: ItemOf<"deal_move" | "cooling" | "close_date" | "meddpicc">, ctx: RowContext): RowParts {
  if (item.kind === "meddpicc") return meddpiccParts(item, ctx);
  return item.kind === "close_date" ? closeDateParts(item, ctx) : dealRowParts(item.kind, item.source);
}
