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

/** The shape of what's loading. It waits a beat before fading in, so quick loads never flash it, then a soft light sweeps across. */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("relative overflow-hidden rounded-md bg-surface-overlay motion-appear motion-shimmer", className)} />;
}

const BEACON_TONE = {
  brand: "text-brand-strong",
  accent: "text-accent",
  warning: "text-warning",
  danger: "text-danger",
} as const;

/**
 * Beacon's signature: a dot that sends out a soft pulse for something live right now, such as a lead
 * waiting, a sync running or an unread alert. Use it sparingly and always beside words that say what
 * is live; with reduced motion it rests as a still dot.
 */
export function Beacon({ tone = "brand", label, className }: { tone?: keyof typeof BEACON_TONE; label?: string; className?: string }) {
  return (
    <span
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      className={cn("relative inline-block size-2 shrink-0 rounded-full bg-current ring-3 ring-current/15 motion-beacon", BEACON_TONE[tone], className)}
    />
  );
}

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <kbd
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded border border-line bg-surface px-1 font-ui text-2xs text-fg-muted shadow-[inset_0_-1px_0_var(--ui-border)]",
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

/** The icon above an empty or error state: a tile inside one faint ring, the beacon at rest. */
function StateMark({ icon: Icon, danger = false }: { icon: LucideIcon; danger?: boolean }) {
  return (
    <span className="relative mb-2.5 grid size-10 place-items-center">
      <span aria-hidden className={cn("absolute -inset-2 rounded-[1.25rem] border", danger ? "border-danger/15" : "border-line-subtle")} />
      <span
        className={cn(
          "grid size-10 place-items-center rounded-xl border shadow-card",
          danger ? "border-danger/20 bg-danger-soft text-danger" : "border-line bg-surface text-fg-muted",
        )}
      >
        <Icon aria-hidden className="size-4.5" />
      </span>
    </span>
  );
}

const stateLayout = "flex flex-col items-center gap-1 px-6 py-14 text-center motion-rise";

export function EmptyState({ title, description, action, icon = Inbox, className }: StateProps) {
  return (
    <div className={cn(stateLayout, className)}>
      <StateMark icon={icon} />
      <p className="text-sm font-medium text-balance text-fg">{title}</p>
      {description ? <p className="max-w-sm text-sm text-pretty text-fg-muted">{description}</p> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ title, description, action, className }: Omit<StateProps, "icon">) {
  return (
    <div role="alert" className={cn(stateLayout, className)}>
      <StateMark icon={AlertTriangle} danger />
      <p className="text-sm font-medium text-balance text-fg">{title}</p>
      {description ? <p className="max-w-sm text-sm text-pretty text-fg-muted">{description}</p> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  );
}
