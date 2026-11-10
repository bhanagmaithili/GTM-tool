import type { ReactNode } from "react";

import { NAV_TARGET } from "@/shared/ui";

/** Where the section bar jumps to for a card that draws nothing when it is empty: it takes no room then either. */
export function Anchor({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div id={id} className={`flex flex-col gap-5 empty:hidden ${NAV_TARGET}`}>
      {children}
    </div>
  );
}
