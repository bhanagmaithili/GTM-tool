import type { ReactNode } from "react";

const TONE = { info: "border-tag-blue-fg/30 bg-tag-blue-bg text-tag-blue-fg", warn: "border-tag-amber-fg/30 bg-tag-amber-bg text-tag-amber-fg", bad: "border-tag-red-fg/30 bg-tag-red-bg text-tag-red-fg", ok: "border-tag-green-fg/30 bg-tag-green-bg text-tag-green-fg" } as const;

/** One plain-words message on the screen the person is looking at (mock screen 6): said, never swallowed. */
export function Notice({ tone, children }: { tone: keyof typeof TONE; children: ReactNode }) {
  return <p role="status" className={`break-words rounded-md border px-3 py-2 text-sm ${TONE[tone] ?? TONE.info}`}>{children}</p>;
}
