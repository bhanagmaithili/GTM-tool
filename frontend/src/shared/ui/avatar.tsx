import { cn } from "@/shared/lib/cn";
import { initials } from "@/shared/lib/format";

export function Avatar({ name, className }: { name: string | null | undefined; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-[10px] font-semibold text-accent",
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

/** An avatar plus a name, or a muted "Unassigned". */
export function Person({ name }: { name: string | null | undefined }) {
  if (!name) return <span className="text-fg-subtle">Unassigned</span>;
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      <Avatar name={name} />
      <span className="truncate">{name}</span>
    </span>
  );
}
