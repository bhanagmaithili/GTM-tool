import type { ItemRename, PicklistOption } from "@/shared/api/generated/model";

/*
 * An option's own choices (a channel's campaigns) are stored on records as "<value>:<choice>", so renaming one
 * must say which saved name it was: the records using the old name follow it. Each edit keeps, per option, the
 * saved names renamed so far and what they're called now.
 */

/** Saved name → current name, for the choices renamed in this edit. */
export type Renamed = Record<string, string>;

interface Edit {
  items: string[];
  renamed: Renamed;
}

/** The saved name a choice in the editor started as, or null when it was added in this edit. */
export function originOf(name: string, saved: string[], renamed: Renamed): string | null {
  const from = Object.entries(renamed).find(([, now]) => now === name)?.[0];
  return from ?? (saved.includes(name) && !(name in renamed) ? name : null);
}

export function renameItem(edit: Edit, index: number, next: string, saved: string[]): Edit {
  const origin = originOf(edit.items[index] ?? "", saved, edit.renamed);
  const renamed = { ...edit.renamed };
  if (origin !== null) {
    if (next === origin) delete renamed[origin];
    else renamed[origin] = next;
  }
  return { items: edit.items.map((item, i) => (i === index ? next : item)), renamed };
}

export function removeItem(edit: Edit, index: number, saved: string[]): Edit {
  const origin = originOf(edit.items[index] ?? "", saved, edit.renamed);
  const renamed = { ...edit.renamed };
  if (origin !== null) delete renamed[origin];
  return { items: edit.items.filter((_, i) => i !== index), renamed };
}

/** What to send with the save: saved choices that now have another name that's still in the list. */
export function renamesFor(options: PicklistOption[], renamed: Record<string, Renamed>): ItemRename[] {
  return options.flatMap((option) =>
    Object.entries(renamed[option.value] ?? {})
      .map(([before, after]) => ({ value: option.value, before, after: after.trim() }))
      .filter(({ before, after }) => after && before !== after && (option.items ?? []).some((item) => item.trim() === after)),
  );
}
