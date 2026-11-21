import type { ReactNode } from "react";

import { Tag } from "@/shared/ui";

/** The muted tag on a field that is saved but that nothing reads yet, so nobody assumes it works. */
export function NotActiveTag() {
  return <Tag color="gray">Saved, not active yet</Tag>;
}

/** A control with the tag under it. */
export function NotActive({ children }: { children: ReactNode }) {
  return <span className="inline-flex flex-col items-start gap-0.5">{children}<NotActiveTag /></span>;
}
