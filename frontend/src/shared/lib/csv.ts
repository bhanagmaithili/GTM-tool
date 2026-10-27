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

/** Save text as a CSV file; the BOM makes Excel read UTF-8 names correctly. */
export function downloadCsv(filename: string, csv: string) {
  downloadBlob(filename, new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" }));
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
