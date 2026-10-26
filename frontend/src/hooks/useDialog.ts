import { useEffect, useRef, type RefObject } from "react";

/**
 * Modal-dialog behaviour for the hand-rolled drawers and modals (deal drawer,
 * Pipeline modals, call drawers). Attach the returned ref to the dialog panel
 * and give that element role="dialog", aria-modal="true", aria-labelledby and
 * tabIndex={-1}. While `enabled`:
 *
 *  - focus moves into the panel (an [autofocus]/[data-autofocus] child, else
 *    the panel itself) and goes back to whatever opened it on close;
 *  - Tab / Shift+Tab cycle inside the panel instead of walking the page
 *    behind the backdrop;
 *  - Escape calls `onClose` — only for the top-most open dialog, and not
 *    while the user is typing in a field (Escape there usually means "cancel
 *    this edit", and closing would throw the edit away);
 *  - <html data-dialog-open> is set, which hides the mobile bottom nav: it is
 *    fixed at z-index 200 and otherwise paints over drawer footers.
 */

type DialogEntry = { panel: RefObject<HTMLElement>; close: () => void };

// Open dialogs, oldest first. Module-level so nested dialogs (a close-reason
// prompt over the deal drawer) agree on which one owns Escape and Tab.
const openDialogs: DialogEntry[] = [];

const FOCUSABLE = [
  "a[href]",
  "area[href]",
  "button:not([disabled])",
  "input:not([disabled]):not([type='hidden'])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "iframe",
  "[contenteditable='true']",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

function isVisible(el: HTMLElement): boolean {
  // checkVisibility() skips display:none descendants (hidden file inputs,
  // collapsed sections). jsdom lacks it; treat everything as visible there.
  const check = (el as HTMLElement & { checkVisibility?: () => boolean }).checkVisibility;
  return typeof check === "function" ? check.call(el) : true;
}

export function focusableWithin(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(isVisible);
}

function isTextEntry(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true;
  if (target instanceof HTMLInputElement) {
    return !["button", "checkbox", "radio", "submit", "reset", "range", "color", "file", "image"].includes(target.type);
  }
  return false;
}

function syncOpenFlag() {
  if (openDialogs.length > 0) document.documentElement.setAttribute("data-dialog-open", "");
  else document.documentElement.removeAttribute("data-dialog-open");
}

export function useDialog<T extends HTMLElement = HTMLDivElement>(
  onClose: () => void,
  enabled = true,
): RefObject<T> {
  const panelRef = useRef<T>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    if (!enabled) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const entry: DialogEntry = { panel: panelRef, close: () => onCloseRef.current() };
    openDialogs.push(entry);
    syncOpenFlag();

    const panel = panelRef.current;
    if (panel && !panel.contains(document.activeElement)) {
      const preferred = panel.querySelector<HTMLElement>("[data-autofocus], [autofocus]");
      (preferred ?? panel).focus({ preventScroll: true });
    }

    const onKeyDown = (event: KeyboardEvent) => {
      if (openDialogs[openDialogs.length - 1] !== entry) return;
      const root = panelRef.current;
      if (!root) return;
      const active = document.activeElement;
      const inside = active instanceof Node && root.contains(active);
      // Focus is in something else the dialog opened outside its own panel
      // (a reply composer, the Zippy panel, a file picker): leave its keys
      // alone instead of closing the dialog or pulling focus back.
      if (!inside && active !== null && active !== document.body) return;
      if (event.key === "Escape") {
        if (event.defaultPrevented || isTextEntry(event.target)) return;
        event.preventDefault();
        entry.close();
        return;
      }
      if (event.key !== "Tab") return;
      const items = focusableWithin(root);
      if (items.length === 0) {
        event.preventDefault();
        root.focus({ preventScroll: true });
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && (!inside || active === first || active === root)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (!inside || active === last)) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);

    return () => {
      document.removeEventListener("keydown", onKeyDown);
      const index = openDialogs.indexOf(entry);
      if (index >= 0) openDialogs.splice(index, 1);
      syncOpenFlag();
      // Hand focus back to the opener unless the user has already moved it
      // somewhere meaningful (focus left on <body> means it was inside the
      // dialog that just went away).
      const active = document.activeElement;
      const focusLost = !active || active === document.body || (panel != null && panel.contains(active));
      if (focusLost && opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, [enabled]);

  return panelRef;
}
