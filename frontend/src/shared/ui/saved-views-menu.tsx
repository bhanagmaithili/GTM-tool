import { Bookmark, Check, Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import { formatNumber } from "@/shared/lib/format";
import { Button } from "./button";
import { Field, Input } from "./form";
import { Dialog, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "./overlay";

interface Props {
  views: { id: string; name: string }[];
  activeId?: string;
  /** How many each holds, once worked out. */
  counts?: Partial<Record<string, number>>;
  onApply: (id: string) => void;
  onDelete: (id: string) => void;
  onSave: (name: string) => void;
  /** View as: the server refuses the write, so there's no saving or deleting. */
  readOnly?: boolean;
  /** The filters on screen aren't a saved view yet: offer to save them right there. */
  offerSave?: boolean;
  /** Fired when the menu opens or closes, to work out counts only when they're looked at. */
  onOpenChange?: (open: boolean) => void;
  /** What the view keeps, for the naming dialog. */
  description: string;
  /** Views that are everyone's, above the person's own. */
  children?: ReactNode;
}

/** A person's own named sets of filters, one click away. Sits beside a page's fixed views. */
export function SavedViewsMenu({ views, activeId, counts, onApply, onDelete, onSave, readOnly, offerSave, onOpenChange, description, children }: Props) {
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const active = views.find((view) => view.id === activeId);

  const save = () => {
    const trimmed = name.trim();
    if (!trimmed) return;
    onSave(trimmed);
    setNaming(false);
    setName("");
  };

  return (
    <>
      {offerSave && !readOnly ? (
        <button type="button" onClick={() => setNaming(true)} className="shrink-0 text-xs font-medium text-accent hover:underline">
          Save as view
        </button>
      ) : null}
      <Menu onOpenChange={onOpenChange}>
        <MenuTrigger asChild>
          <Button size="sm" variant={active ? "secondary" : "ghost"} aria-label="Your saved views" className="shrink-0">
            <Bookmark /> {active?.name ?? "Views"}
          </Button>
        </MenuTrigger>
        <MenuContent align="start" className="w-64">
          {children}
          <MenuLabel>Your views</MenuLabel>
          {views.map((view) => (
            <MenuItem key={view.id} onSelect={() => onApply(view.id)} className="group">
              {view.id === activeId ? <Check /> : <span className="size-4" />}
              <span className="min-w-0 flex-1 truncate">{view.name}</span>
              {counts?.[view.id] === undefined ? null : <span className="text-xs text-fg-subtle tabular-nums">{formatNumber(counts[view.id] as number)}</span>}
              {readOnly ? null : (
                <button
                  type="button"
                  aria-label={`Delete the view ${view.name}`}
                  className="rounded p-0.5 text-fg-subtle opacity-0 group-hover:opacity-100 group-data-[highlighted]:opacity-100 hover:text-danger"
                  onClick={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    onDelete(view.id);
                  }}
                >
                  <Trash2 className="size-3.5" />
                </button>
              )}
            </MenuItem>
          ))}
          {views.length ? null : <p className="px-2 py-1.5 text-sm text-fg-muted">Set some filters, then save them here.</p>}
          {readOnly ? null : (
            <>
              <MenuSeparator />
              <MenuItem onSelect={() => setNaming(true)}>
                <Plus /> Save these filters as a view…
              </MenuItem>
            </>
          )}
        </MenuContent>
      </Menu>
      <Dialog
        open={naming}
        onOpenChange={setNaming}
        title="Save as a view"
        description={description}
        footer={
          <>
            <Button onClick={() => setNaming(false)}>Cancel</Button>
            <Button variant="primary" disabled={!name.trim()} onClick={save}>
              Save view
            </Button>
          </>
        }
      >
        <Field label="Name">
          <Input autoFocus value={name} placeholder="e.g. My champions to call" onChange={(event) => setName(event.target.value)} onKeyDown={(event) => event.key === "Enter" && save()} />
        </Field>
      </Dialog>
    </>
  );
}
