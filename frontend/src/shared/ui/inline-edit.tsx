import * as PopoverPrimitive from "@radix-ui/react-popover";
import { Check, Pencil } from "lucide-react";
import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { Spinner } from "./feedback";
import { Input, Textarea } from "./form";
import { floatingSurface } from "./overlay";

interface Option {
  value: string;
  label: string;
}

interface InlineEditProps {
  /** What the value is, for screen readers and the empty prompt ("Add industry"). */
  label: string;
  value: string | number | null | undefined;
  /** How the value shows when not editing; defaults to the value itself. */
  display?: ReactNode;
  kind?: "text" | "number" | "date" | "textarea" | "select";
  options?: Option[];
  /** For selects: the label of the empty choice. */
  emptyLabel?: string;
  readOnly?: boolean;
  /** Resolve to finish editing; reject to keep the editor open (the caller reports the error). */
  onSave: (value: string | null) => Promise<unknown>;
  className?: string;
}

const view =
  "group/edit -mx-1.5 flex min-h-7 w-[calc(100%+0.75rem)] items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-sm " +
  "transition-colors duration-(--ui-duration-base) hover:bg-surface-overlay hover:duration-0 " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";

/** Click to edit in place: Enter or leaving the field saves, Escape cancels. */
export function InlineEdit({ label, value, display, kind = "text", options = [], emptyLabel, readOnly, onSave, className }: InlineEditProps) {
  const [editing, setEditingState] = useState(false);
  const [saving, setSaving] = useState(false);
  // One save per editing session: Enter followed by the blur it causes must not save twice.
  const open = useRef(false);
  const setEditing = (next: boolean) => {
    open.current = next;
    setEditingState(next);
  };
  const current = value === null || value === undefined ? "" : String(value);
  const shown = display ?? (current ? <span className="min-w-0 break-words whitespace-pre-line">{current}</span> : null);

  if (readOnly) return <div className={cn("min-h-7 py-1 text-sm", className)}>{shown ?? <span className="text-fg-subtle">—</span>}</div>;

  const commit = async (next: string) => {
    if (!open.current) return;
    const cleaned = next.trim();
    if (cleaned === current.trim()) return setEditing(false);
    open.current = false;
    setSaving(true);
    try {
      await onSave(cleaned === "" ? null : cleaned);
      setEditing(false);
    } catch {
      // Stay open so nothing typed is lost; the caller has said what went wrong.
      open.current = true;
    } finally {
      setSaving(false);
    }
  };

  const placeholder = <span className="text-fg-subtle">{emptyLabel ?? `Add ${label.toLowerCase()}`}</span>;

  if (kind === "select") {
    const chosen = options.find((option) => option.value === current);
    return (
      <PopoverPrimitive.Root open={editing} onOpenChange={setEditing}>
        <PopoverPrimitive.Trigger className={cn(view, className)} aria-label={`Change ${label}`} disabled={saving}>
          <span className="min-w-0 flex-1 truncate">{shown ?? (chosen ? chosen.label : placeholder)}</span>
          {saving ? <Spinner className="size-3.5" /> : null}
        </PopoverPrimitive.Trigger>
        <PopoverPrimitive.Portal>
          <PopoverPrimitive.Content align="start" sideOffset={4} className={cn(floatingSurface, "max-h-72 w-56 overflow-y-auto p-1")}>
            {[{ value: "", label: emptyLabel ?? "None" }, ...options].map((option) => (
              <button
                key={option.value || "none"}
                type="button"
                className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-sm hover:bg-surface-overlay active:bg-line focus-visible:bg-surface-overlay focus-visible:outline-none"
                onClick={() => {
                  void commit(option.value);
                  setEditingState(false);
                }}
              >
                <Check className={cn("size-3.5", option.value !== current && "invisible")} />
                <span className={cn("truncate", !option.value && "text-fg-muted")}>{option.label}</span>
              </button>
            ))}
          </PopoverPrimitive.Content>
        </PopoverPrimitive.Portal>
      </PopoverPrimitive.Root>
    );
  }

  if (!editing) {
    return (
      <button type="button" className={cn(view, kind === "textarea" && "items-start", className)} aria-label={`Edit ${label}`} onClick={() => setEditing(true)}>
        <span className="min-w-0 flex-1">{shown ?? placeholder}</span>
        <Pencil aria-hidden className="size-3 shrink-0 text-fg-subtle opacity-0 transition-opacity duration-(--ui-duration-fast) group-hover/edit:opacity-100 group-focus-visible/edit:opacity-100" />
      </button>
    );
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      setEditing(false);
    } else if (event.key === "Enter" && (kind !== "textarea" || event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      void commit(event.currentTarget.value);
    }
  };

  return (
    <div className={cn("relative", className)}>
      {kind === "textarea" ? (
        <>
          <Textarea
            autoFocus
            aria-label={label}
            defaultValue={current}
            readOnly={saving}
            onKeyDown={onKeyDown}
            onBlur={(event) => void commit(event.currentTarget.value)}
            className="min-h-24"
          />
          <p className="mt-1 text-2xs text-fg-subtle">{saving ? "Saving…" : "⌘/Ctrl + Enter to save · Esc to cancel"}</p>
        </>
      ) : (
        <Input
          autoFocus
          aria-label={label}
          type={kind === "number" || kind === "date" ? kind : "text"}
          min={kind === "number" ? 0 : undefined}
          defaultValue={current}
          readOnly={saving}
          onKeyDown={onKeyDown}
          onBlur={(event) => void commit(event.currentTarget.value)}
          className="h-7"
        />
      )}
    </div>
  );
}
