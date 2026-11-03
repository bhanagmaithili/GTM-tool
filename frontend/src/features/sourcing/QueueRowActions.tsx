import { ChevronDown } from "lucide-react";

import type { QueueRow } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuTrigger } from "@/shared/ui";
import { AgencyActions } from "./AgencyActions";
import { canReview } from "./evidence";

export type ReviewAction = "approve" | "ignore" | "comment";
export type IgnoreChoice = "not_a_fit" | "review_later" | "duplicate" | "other";

const IGNORE_CHOICES: { value: IgnoreChoice; label: string }[] = [
  { value: "not_a_fit", label: "Not a fit" },
  { value: "review_later", label: "Review later" },
  { value: "duplicate", label: "Duplicate" },
  { value: "other", label: "Other" },
];

interface Props {
  row: QueueRow;
  onAction: (action: ReviewAction, id: string) => void;
  onIgnore: (id: string, reason: IgnoreChoice) => void;
  /** A sales row that's really a partner goes to Partner sourcing (Annie, 46.6). Only for people who work in Partnerships. */
  onRoute?: (id: string) => void;
}

/** Approve, Ignore with its reason, Comment, right on the row. */
export function QueueRowActions({ row, onAction, onIgnore, onRoute }: Props) {
  if (row.status === "agency_review") return <AgencyActions id={row.id} company={row.company_name} onApprove={() => onAction("approve", row.id)} />;
  if (!canReview(row)) return <span className="text-fg-subtle">—</span>;
  // Menus open in a portal, but their clicks still bubble through React to the row.
  return (
    <span className="flex items-center gap-1" data-row-action onClick={(event) => event.stopPropagation()}>
      <Button size="sm" onClick={() => onAction("approve", row.id)}>
        Approve
      </Button>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" variant="ghost">
            Ignore <ChevronDown aria-hidden className="size-3" />
          </Button>
        </MenuTrigger>
        <MenuContent>
          {IGNORE_CHOICES.map((choice) => (
            <MenuItem key={choice.value} onSelect={() => onIgnore(row.id, choice.value)}>
              {choice.label}
            </MenuItem>
          ))}
          {onRoute && row.section === "sales" ? (
            <MenuItem data-tour="route-to-partnerships" onSelect={() => onRoute(row.id)}>
              It's a partner: route to Partnerships
            </MenuItem>
          ) : null}
        </MenuContent>
      </Menu>
      <Button size="sm" variant="ghost" onClick={() => onAction("comment", row.id)}>
        Comment
      </Button>
    </span>
  );
}
