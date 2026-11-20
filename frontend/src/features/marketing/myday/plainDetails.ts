/** Marketing My day: a task's details in plain words. The import's bookkeeping lines (Type, Owner (from the backlog), Source) stay on the record but are not shown in the drawer. */
const INTERNAL = /^\s*(Type|Owner \(from the backlog\)|Source)\s*:/i;

export function plainDetails(text: string | null | undefined): string | null {
  if (!text) return null;
  const kept = text.split("\n").filter((line) => !INTERNAL.test(line));
  return kept.join("\n").trim() || null;
}
