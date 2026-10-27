import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, Inbox, Loader2, type LucideIcon } from "lucide-react";
import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

const tagVariants = cva(
  "inline-flex h-5 max-w-full items-center gap-1 rounded-[5px] px-1.5 text-xs font-medium whitespace-nowrap",
  {
    variants: {
      color: {
        gray: "bg-tag-gray-bg text-tag-gray-fg",
        blue: "bg-tag-blue-bg text-tag-blue-fg",
        green: "bg-tag-green-bg text-tag-green-fg",
        amber: "bg-tag-amber-bg text-tag-amber-fg",
        red: "bg-tag-red-bg text-tag-red-fg",
        purple: "bg-tag-purple-bg text-tag-purple-fg",
        pink: "bg-tag-pink-bg text-tag-pink-fg",
        teal: "bg-tag-teal-bg text-tag-teal-fg",
        orange: "bg-tag-orange-bg text-tag-orange-fg",
      },
    },
    defaultVariants: { color: "gray" },
  },
);

export type TagColor = NonNullable<VariantProps<typeof tagVariants>["color"]>;

/** A coloured label for a value from a list: tier, status, persona, source. */
export function Tag({
  color,
  dot = false,
  className,
  children,
  ...props
}: Omit<HTMLAttributes<HTMLSpanElement>, "color"> & { color?: TagColor; dot?: boolean }) {
  return (
    <span className={cn(tagVariants({ color }), className)} {...props}>
      {dot ? <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-current" /> : null}
      <span className="truncate">{children}</span>
    </span>
  );
}

const TONE_COLOR = {
  neutral: "gray",
  accent: "blue",
  success: "green",
  warning: "amber",
  danger: "red",
  info: "blue",
} as const satisfies Record<string, TagColor>;

export type BadgeTone = keyof typeof TONE_COLOR;

/** A tag coloured by meaning rather than by value. */
export function Badge({ tone = "neutral", ...props }: Omit<HTMLAttributes<HTMLSpanElement>, "color"> & { tone?: BadgeTone }) {
  return <Tag color={TONE_COLOR[tone]} {...props} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 aria-hidden className={cn("size-4 animate-spin text-fg-muted", className)} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-md bg-surface-overlay", className)} />;
}

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded border border-line bg-surface px-1 font-ui text-2xs text-fg-muted",
        className,
      )}
    >
      {children}
    </kbd>
  );
}

interface StateProps {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  icon?: LucideIcon;
  className?: string;
}

export function EmptyState({ title, description, action, icon: Icon = Inbox, className }: StateProps) {
  return (
    <div className={cn("flex flex-col items-center gap-1.5 px-6 py-14 text-center", className)}>
      <span className="mb-1 grid size-9 place-items-center rounded-lg border border-line bg-surface-raised text-fg-subtle">
        <Icon aria-hidden className="size-4.5" />
      </span>
      <p className="text-sm font-medium text-fg">{title}</p>
      {description ? <p className="max-w-sm text-sm text-fg-muted">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ title, description, action, className }: Omit<StateProps, "icon">) {
  return (
    <div role="alert" className={cn("flex flex-col items-center gap-1.5 px-6 py-14 text-center", className)}>
      <span className="mb-1 grid size-9 place-items-center rounded-lg bg-danger-soft text-danger">
        <AlertTriangle aria-hidden className="size-4.5" />
      </span>
      <p className="text-sm font-medium text-fg">{title}</p>
      {description ? <p className="max-w-sm text-sm text-fg-muted">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}
