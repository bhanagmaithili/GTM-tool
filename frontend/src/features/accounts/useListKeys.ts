import { useEffect, useState } from "react";

function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  return Boolean(el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)));
}

interface Options<Row> {
  rows: Row[] | undefined;
  onOpen: (row: Row) => void;
  onToggle: (row: Row) => void;
  /** 1 to 5 switch views. */
  onView: (index: number) => void;
  /** "?" lists these. */
  onHelp: () => void;
  /** The search box "/" jumps to. */
  searchLabel?: string;
}

/** "/" searches, j and k move, Enter opens, x selects, 1 to 5 switch views, "?" lists them. Off while typing or in a dialog. */
export function useListKeys<Row>({ rows, onOpen, onToggle, onView, onHelp, searchLabel = "Search accounts" }: Options<Row>): number {
  const [index, setIndex] = useState(-1);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (typing(event.target) || event.metaKey || event.ctrlKey || event.altKey || document.querySelector("[role=dialog]")) return;
      const row = rows?.[index];
      if (event.key === "/") {
        event.preventDefault();
        document.querySelector<HTMLInputElement>(`input[aria-label="${searchLabel}"]`)?.focus();
      } else if (event.key === "j") setIndex((at) => Math.min(at + 1, (rows?.length ?? 1) - 1));
      else if (event.key === "k") setIndex((at) => Math.max(at - 1, 0));
      else if (event.key === "Enter" && row) onOpen(row);
      else if (event.key === "x" && row) onToggle(row);
      else if (/^[1-5]$/.test(event.key)) onView(Number(event.key) - 1);
      else if (event.key === "?") onHelp();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, onHelp, onOpen, onToggle, onView, rows, searchLabel]);
  return index;
}
