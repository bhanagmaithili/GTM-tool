/** The anchor name of a card title or setting label: what `data-setting` holds and what the search opens (`?find=`).
 *  scripts/settings-index.mjs has the same function, and a test keeps them equal. */
export function slug(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}
