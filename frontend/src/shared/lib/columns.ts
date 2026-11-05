/*
 * Which table columns a person sees, and in what order. The layout is stored
 * per person (see usePreference); columns added to a table later show up by
 * their default, so saved layouts never hide new information by accident.
 */

export interface ColumnOption {
  id: string;
  label: string;
  /** Off unless the person turns it on. */
  defaultHidden?: boolean;
  /** Always shown, always first (the record's name). */
  locked?: boolean;
}

export interface ColumnLayout {
  order: string[];
  hidden: string[];
}

export interface ResolvedColumn extends ColumnOption {
  visible: boolean;
}

export function resolveColumns(options: ColumnOption[], layout: ColumnLayout | null): ResolvedColumn[] {
  const byId = new Map(options.map((option) => [option.id, option]));
  const known = new Set(layout?.order ?? []);
  const hidden = new Set(layout?.hidden ?? []);
  const ids = [...(layout?.order ?? []).filter((id) => byId.has(id)), ...options.filter((option) => !known.has(option.id)).map((option) => option.id)];
  const resolved = ids.map((id) => {
    const option = byId.get(id) as ColumnOption;
    const visible = Boolean(option.locked) || (known.has(id) ? !hidden.has(id) : !option.defaultHidden);
    return { ...option, visible };
  });
  return [...resolved.filter((column) => column.locked), ...resolved.filter((column) => !column.locked)];
}

export function layoutOf(columns: ResolvedColumn[]): ColumnLayout {
  return { order: columns.map((column) => column.id), hidden: columns.filter((column) => !column.visible).map((column) => column.id) };
}

/** Column definitions in the person's order, leaving out the hidden ones. */
export function pickColumns<T extends { id?: string }>(definitions: T[], columns: ResolvedColumn[]): T[] {
  const byId = new Map(definitions.map((definition) => [definition.id, definition]));
  return columns.filter((column) => column.visible && byId.has(column.id)).map((column) => byId.get(column.id) as T);
}

// Channel is marketing's, so the Sales view doesn't offer it; every other view lists marketing's accounts too (Rakesh, 5 Nov).
const MARKETING_ONLY = new Set(["channel"]);

/** The columns a list offers: only the Sales view leaves out marketing's own. */
export function columnsFor(options: ColumnOption[], origin: string): ColumnOption[] {
  return origin === "sales" ? options.filter((option) => !MARKETING_ONLY.has(option.id)) : options;
}
