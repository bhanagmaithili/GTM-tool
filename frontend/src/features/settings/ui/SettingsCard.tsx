import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { Button, Card } from "@/shared/ui";
import { slug } from "../anchors";

interface Props {
  tour?: string;
  title: string;
  /** One or two sentences: what this controls and when it matters. */
  description?: ReactNode;
  icon?: ReactNode;
  /** A status beside the title, e.g. "Connected". */
  status?: ReactNode;
  /** Buttons that act right away (connect, sync now), beside the title. */
  actions?: ReactNode;
  children?: ReactNode;
  /** The save bar, shown while there are unsaved changes. */
  save?: { dirty: boolean; saving?: boolean; onSave: () => void; onDiscard: () => void; label?: string; disabled?: boolean };
  /** Shown instead of editable controls' save bar when the viewer can only read. */
  readOnlyNote?: string;
  className?: string;
  id?: string;
}

/** One group of related settings: a title that says what it's for, its controls, and one place to save them. */
export function SettingsCard({ title, description, icon, status, actions, children, save, readOnlyNote, className, id, tour }: Props) {
  return (
    <Card id={id} data-tour={tour} data-setting={slug(title)} className={cn("min-w-0 scroll-mt-20", className)}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line-subtle px-4 py-3">
        <div className="min-w-0 flex-1 basis-72">
          <h2 className="flex items-center gap-2 text-sm font-medium text-fg">
            {icon}
            {title}
            {status}
          </h2>
          {description ? <p className="mt-0.5 text-sm text-fg-muted">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children ? <div className="flex flex-col divide-y divide-line-subtle">{children}</div> : null}
      {readOnlyNote ? <p className="border-t border-line-subtle px-4 py-2.5 text-xs text-fg-muted">{readOnlyNote}</p> : null}
      {save?.dirty ? (
        <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-2 rounded-b-lg border-t border-line bg-surface-raised px-4 py-2.5">
          <span className="mr-auto text-xs text-fg-muted">Unsaved changes</span>
          <Button size="sm" variant="ghost" onClick={save.onDiscard} disabled={save.saving}>
            Discard
          </Button>
          <Button size="sm" variant="primary" onClick={save.onSave} disabled={save.saving || save.disabled}>
            {save.saving ? "Saving…" : (save.label ?? "Save changes")}
          </Button>
        </div>
      ) : null}
    </Card>
  );
}

interface RowProps {
  label: ReactNode;
  description?: ReactNode;
  /** The control, on the right on wide screens and below the label on phones. */
  children?: ReactNode;
  /** Put the control under the label at every width (long editors). */
  stacked?: boolean;
  className?: string;
}

/** A setting: what it is on the left, the control on the right. */
export function SettingRow({ label, description, children, stacked, className }: RowProps) {
  return (
    <div data-setting={typeof label === "string" ? slug(label) : undefined} className={cn("flex flex-col gap-2 px-4 py-3", !stacked && "sm:flex-row sm:items-center sm:justify-between sm:gap-6", className)}>
      <div className={cn("min-w-0", !stacked && "sm:max-w-md")}>
        <div className="text-sm text-fg">{label}</div>
        {description ? <div className="mt-0.5 text-xs text-fg-muted">{description}</div> : null}
      </div>
      {children ? <div className={cn("min-w-0", !stacked && "sm:shrink-0")}>{children}</div> : null}
    </div>
  );
}
