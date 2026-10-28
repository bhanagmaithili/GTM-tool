import { ArrowDown, ArrowUp, Columns3, Lock } from "lucide-react";
import { useState } from "react";

import { layoutOf, type ColumnLayout, type ResolvedColumn } from "@/shared/lib/columns";
import { Button } from "./button";
import { Popover, PopoverContent, PopoverTrigger } from "./overlay";

interface Props {
  columns: ResolvedColumn[];
  onChange: (layout: ColumnLayout | null) => void;
}

/** Show, hide and reorder a table's columns. The layout is saved for this person only. */
export function ColumnChooser({ columns, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const shown = columns.filter((column) => column.visible).length;

  const move = (index: number, by: -1 | 1) => {
    const next = [...columns];
    const target = index + by;
    if (target < 0 || target >= next.length || next[target].locked) return;
    [next[index], next[target]] = [next[target], next[index]];
    onChange(layoutOf(next));
  };
  const toggle = (id: string) => onChange(layoutOf(columns.map((column) => (column.id === id ? { ...column, visible: !column.visible } : column))));

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" aria-label="Choose columns">
          <Columns3 /> <span className="max-sm:hidden">Columns</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-64 p-1">
        <p className="px-2 pt-1.5 pb-1 text-xs text-fg-muted">
          {shown} of {columns.length} shown · saved for you
        </p>
        <ul className="max-h-80 overflow-y-auto">
          {columns.map((column, index) => (
            <li key={column.id} className="group/col flex h-8 items-center gap-2 rounded-md px-2 text-sm hover:bg-surface-overlay">
              <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                {column.locked ? (
                  <Lock aria-hidden className="size-3.5 text-fg-subtle" />
                ) : (
                  <input type="checkbox" checked={column.visible} onChange={() => toggle(column.id)} className="size-3.5 accent-accent" />
                )}
                <span className={column.visible ? "truncate text-fg" : "truncate text-fg-muted"}>{column.label}</span>
              </label>
              {column.locked ? null : (
                <span className="flex opacity-0 group-hover/col:opacity-100 focus-within:opacity-100">
                  <button type="button" aria-label={`Move ${column.label} up`} onClick={() => move(index, -1)} className="rounded p-0.5 text-fg-muted hover:bg-surface hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <ArrowUp className="size-3.5" />
                  </button>
                  <button type="button" aria-label={`Move ${column.label} down`} onClick={() => move(index, 1)} className="rounded p-0.5 text-fg-muted hover:bg-surface hover:text-fg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                    <ArrowDown className="size-3.5" />
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
        <div className="border-t border-line p-1 pt-1.5">
          <Button size="xs" variant="ghost" onClick={() => onChange(null)}>
            Reset to default
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
