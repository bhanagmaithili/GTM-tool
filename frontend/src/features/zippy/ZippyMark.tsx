import { cn } from "@/shared/lib/cn";

/** Zippy wears the beacon.li mark: the white b and its leaf-green square on the near-black tile. */
export function ZippyMark({ className, live }: { className?: string; live?: boolean }) {
  return (
    <span className={cn("relative inline-flex shrink-0", className)}>
      <img src="/beacon-logo.jpg" alt="" aria-hidden className="size-full rounded-[22%] object-cover" />
      {live ? <span aria-hidden className="absolute -right-0.5 -bottom-0.5 size-2 rounded-[2px] bg-brand ring-2 ring-surface" /> : null}
    </span>
  );
}

/** Three green squares stepping in turn: Zippy is working. */
export function Working({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs text-fg-muted">
      <span aria-hidden className="inline-flex gap-[3px]">
        <span className="size-1.5 animate-pulse rounded-[1px] bg-brand" />
        <span className="size-1.5 animate-pulse rounded-[1px] bg-brand [animation-delay:150ms]" />
        <span className="size-1.5 animate-pulse rounded-[1px] bg-brand [animation-delay:300ms]" />
      </span>
      {label}
    </span>
  );
}
