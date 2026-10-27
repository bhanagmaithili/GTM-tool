import { cn } from "@/shared/lib/cn";
import { initials } from "@/shared/lib/format";

// The same name always gets the same colour, so people and companies are easy to spot in lists.
const PALETTE = [
  "bg-tag-blue-bg text-tag-blue-fg",
  "bg-tag-green-bg text-tag-green-fg",
  "bg-tag-purple-bg text-tag-purple-fg",
  "bg-tag-amber-bg text-tag-amber-fg",
  "bg-tag-pink-bg text-tag-pink-fg",
  "bg-tag-teal-bg text-tag-teal-fg",
  "bg-tag-orange-bg text-tag-orange-fg",
  "bg-tag-red-bg text-tag-red-fg",
];

function colourFor(name: string): string {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return PALETTE[hash % PALETTE.length];
}

const SIZES = {
  xs: "size-4 text-[8px]",
  sm: "size-5 text-[9px]",
  md: "size-6 text-[10px]",
  lg: "size-9 text-xs",
  xl: "size-11 text-sm",
} as const;

interface AvatarProps {
  name: string | null | undefined;
  size?: keyof typeof SIZES;
  /** Companies get a rounded square, people a circle. */
  shape?: "circle" | "square";
  className?: string;
}

export function Avatar({ name, size = "md", shape = "circle", className }: AvatarProps) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 items-center justify-center font-semibold",
        shape === "circle" ? "rounded-full" : "rounded-md",
        name ? colourFor(name) : "bg-surface-overlay text-fg-subtle",
        SIZES[size],
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

/** An avatar plus a name, or a muted "Unassigned". */
export function Person({ name, size = "sm", className }: { name: string | null | undefined; size?: AvatarProps["size"]; className?: string }) {
  if (!name) return <span className={cn("text-fg-subtle", className)}>Unassigned</span>;
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-1.5", className)}>
      <Avatar name={name} size={size} />
      <span className="truncate">{name}</span>
    </span>
  );
}
