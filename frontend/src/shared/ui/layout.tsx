import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

/** Root of every page: a full-bleed canvas the page lays out itself. It fades in as you arrive, so pages and loaded records don't snap in. */
export function Page({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex min-h-full flex-col bg-surface font-ui text-sm text-fg motion-fade", className)} {...props} />;
}

interface PageHeaderProps {
  title: ReactNode;
  /** A small icon or record mark before the title. */
  icon?: ReactNode;
  /** Muted text after the title, e.g. a count. */
  meta?: ReactNode;
  /** Above the title: breadcrumbs or a back link. */
  eyebrow?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}

/** The bar at the top of a page: what you're looking at, and its main actions. */
export function PageHeader({ title, icon, meta, eyebrow, description, actions, className }: PageHeaderProps) {
  return (
    <header className={cn("flex min-h-13 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-line px-4 py-2.5 md:px-6", className)}>
      <div className="flex min-w-0 items-center gap-2.5">
        {icon}
        <div className="min-w-0">
          {eyebrow ? <div className="text-xs text-fg-muted">{eyebrow}</div> : null}
          {/* On a narrow screen the meta (a date, a count) wraps under the title instead of cutting it short. */}
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            <h1 className="truncate text-base font-semibold tracking-tight text-fg">{title}</h1>
            {meta ? <span className="shrink-0 text-sm text-fg-subtle tabular-nums">{meta}</span> : null}
          </div>
          {description ? <p className="mt-0.5 text-sm text-pretty text-fg-muted">{description}</p> : null}
        </div>
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/** A row of filters and view controls under a page header. */
export function Toolbar({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex flex-wrap items-center gap-2 border-b border-line px-4 py-2 md:px-6", className)} {...props} />;
}

/** A square icon chip for page headers and record marks. */
export function IconMark({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cn("grid size-7 shrink-0 place-items-center rounded-md bg-tag-blue-bg text-tag-blue-fg [&_svg]:size-4", className)}>
      {children}
    </span>
  );
}

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <section className={cn("rounded-lg border border-line bg-surface", className)} {...props} />;
}

export function CardHeader({ title, actions, className }: { title: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex h-10 items-center justify-between gap-2 border-b border-line-subtle px-4", className)}>
      <h2 className="text-sm font-medium text-fg">{title}</h2>
      {actions}
    </div>
  );
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-4 py-3", className)} {...props} />;
}

/** A label/value pair for record field panels. */
export function KeyValue({ label, children, className }: { label: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("grid min-h-8 grid-cols-[minmax(6.5rem,36%)_1fr] items-center gap-3 text-sm", className)}>
      <dt className="truncate text-fg-muted">{label}</dt>
      <dd className="min-w-0 break-words text-fg">{children}</dd>
    </div>
  );
}
