import { AlertTriangle } from "lucide-react";

import { Button } from "@/shared/ui";
import type { RowParts } from "./shared";
import type { ItemOf } from "../types";

/** A send that can't go without them. The three buttons are on the card it points to. */
export function deliveryParts(item: ItemOf<"needs_you">): RowParts {
  const { source } = item;
  return {
    kind: item.kind,
    mark: <AlertTriangle />,
    title: `${source.name}: ${source.channel_label} didn't go`,
    href: `/prospects/${source.contact_id}`,
    subtitle: source.reason ?? undefined,
    tag: { label: "Needs you", color: "red" },
    primary: (ink) => (
      <Button asChild size="sm" variant={ink}>
        <a href="#what-went-out">Sort it out</a>
      </Button>
    ),
    label: `${source.name}: ${source.channel_label} needs you. ${source.reason ?? ""}`,
  };
}
