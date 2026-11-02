import type { ReactNode } from "react";

import { Tooltip } from "@/shared/ui";

/** A card's heading: its icon and name, with what it counts on hover. */
export function CardTitle({ icon, hint, children }: { icon: ReactNode; hint?: string; children: ReactNode }) {
  const body = (
    <span className="inline-flex items-center gap-2">
      {icon} {children}
    </span>
  );
  return hint ? <Tooltip content={hint}>{body}</Tooltip> : body;
}
