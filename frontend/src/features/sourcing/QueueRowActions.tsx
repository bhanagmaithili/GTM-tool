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
}

/** Approve, Ignore with its reason, Comment, right on the row. */
export function QueueRowActions({ row, onAction, onIgnore }: Props) {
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
        </MenuContent>
      </Menu>
      <Button size="sm" variant="ghost" onClick={() => onAction("comment", row.id)}>
        Comment
      </Button>
    </span>
  );
}
