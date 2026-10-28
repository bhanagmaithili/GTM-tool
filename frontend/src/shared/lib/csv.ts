import { toast } from "sonner";

import { apiFetch, isApiError } from "@/shared/api/http";

type Cell = string | number | boolean | null | undefined;

// A cell starting with these runs as a formula in spreadsheets; prefix it so it stays text.
const FORMULA = /^[=+\-@\t\r]/;

function cell(value: Cell): string {
  let text = value === null || value === undefined ? "" : String(value);
  if (FORMULA.test(text)) text = `'${text}`;
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** Rows (the first one the header) as CSV text, safe to open in Excel or Sheets. */
export function toCsv(rows: Cell[][]): string {
  return rows.map((line) => line.map(cell).join(",")).join("\r\n");
}

/**
 * Save text as a CSV file; the BOM makes Excel read UTF-8 names correctly. An export needs the
 * "Export lists" permission and goes in the audit log first; a blank template isn't an export.
 * False when it was refused (it has said why), so callers don't report a download that didn't happen.
 */
export async function downloadCsv(filename: string, csv: string): Promise<boolean> {
  if (!/template/i.test(filename)) {
    try {
      await apiFetch("/api/v2/access/exports", { method: "POST", body: JSON.stringify({ what: filename, rows: Math.max(0, csv.trimEnd().split("\n").length - 1) }) });
    } catch (error) {
      toast.error(isApiError(error) && error.status === 403 ? "Exports aren't part of your role." : "Couldn't start the export");
      return false;
    }
  }
  downloadBlob(filename, new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
  return true;
}

/** Save a file the server sent. */
export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

/** "prospects-2026-10-26.csv" */
export function datedFilename(name: string): string {
  return `${name}-${new Date().toISOString().slice(0, 10)}.csv`;
}

/**
 * Rows of cells from a CSV file: quoted cells, doubled quotes, commas and line breaks inside quotes, CRLF or LF.
 * The delimiter is read off the first line, so semicolon and tab files (Excel in Europe, some event tools) work too.
 */
export function parseCsv(text: string): string[][] {
  const input = text.replace(/^\uFEFF/, "");
  const end = input.search(/\r?\n/);
  const firstLine = end < 0 ? input : input.slice(0, end);
  const counts = [",", ";", "\t"].map((d) => [d, firstLine.split(d).length] as const);
  const delimiter = counts.reduce((best, next) => (next[1] > best[1] ? next : best))[0];
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < input.length; i += 1) {
    const char = input[i];
    if (quoted) {
      if (char !== '"') cell += char;
      else if (input[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else quoted = false;
    } else if (char === '"') quoted = true;
    else if (char === delimiter) {
      row.push(cell);
      cell = "";
    } else if (char === "\n" || char === "\r") {
      if (char === "\r" && input[i + 1] === "\n") i += 1;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
    } else cell += char;
  }
  if (cell || row.length) rows.push([...row, cell]);
  return rows.filter((r) => r.some((value) => value.trim()));
}
