/** Classic and rebuilt numbers side by side, matched by rep name so a rep on one side only still shows. */
export interface Pair {
  classic: number | null;
  rebuilt: number | null;
}

export interface ComparedRow {
  name: string;
  values: Pair[];
}

export interface Metric<C, R> {
  label: string;
  classic: (row: C) => number;
  rebuilt: (row: R) => number;
}

const key = (name: string) => name.trim().toLowerCase().replace(/\s+/g, " ");

export function compareRows<C, R>(classic: C[], rebuilt: R[], names: { classic: (row: C) => string; rebuilt: (row: R) => string }, metrics: Metric<C, R>[]): ComparedRow[] {
  const rows = new Map<string, { name: string; classic?: C; rebuilt?: R }>();
  for (const row of rebuilt) rows.set(key(names.rebuilt(row)), { name: names.rebuilt(row), rebuilt: row });
  for (const row of classic) {
    const found = rows.get(key(names.classic(row)));
    rows.set(key(names.classic(row)), { name: found?.name ?? names.classic(row), rebuilt: found?.rebuilt, classic: row });
  }
  return [...rows.values()].map((row) => ({
    name: row.name,
    values: metrics.map((metric) => ({
      classic: row.classic === undefined ? null : metric.classic(row.classic),
      rebuilt: row.rebuilt === undefined ? null : metric.rebuilt(row.rebuilt),
    })),
  }));
}

/** Each column's total on each side; a side with no rows stays empty. */
export function columnTotals(rows: ComparedRow[], columns: number): Pair[] {
  const sum = (side: "classic" | "rebuilt", column: number) => {
    const values = rows.map((row) => row.values[column]?.[side]).filter((value): value is number => value !== null && value !== undefined);
    return values.length ? values.reduce((total, value) => total + value, 0) : null;
  };
  return Array.from({ length: columns }, (_, column) => ({ classic: sum("classic", column), rebuilt: sum("rebuilt", column) }));
}
