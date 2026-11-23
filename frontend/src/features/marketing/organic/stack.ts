/** Under 640px a table becomes stacked cards (the buttons must never sit off screen); from 640px up it is the table. One set of rows: only the classes change, so the same text and buttons are on both. */
export const TABLE = "block w-full text-left text-sm sm:table sm:min-w-[44rem]";
export const HEAD = "hidden text-xs text-fg-muted sm:table-header-group";
export const BODY = "block sm:table-row-group";
export const ROW = "mb-3 block rounded-lg border border-line p-3 align-top sm:mb-0 sm:table-row sm:rounded-none sm:border-0 sm:border-t sm:border-line-subtle sm:p-0";
/** A cell: on a phone it is its own line with its column name in front; on a wide screen a normal cell. */
export const cell = (extra = "") => `block py-1 before:mr-2 before:text-xs before:text-fg-muted before:content-[attr(data-label)] sm:table-cell sm:py-2 sm:before:content-none ${extra}`.trim();
