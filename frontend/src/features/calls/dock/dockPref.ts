import { useSyncExternalStore } from "react";

/* The rep can hide the docked phone on this browser and bring it back from Settings > Connections. */

const KEY = "crm.aircall.dock.hidden";
const listeners = new Set<() => void>();

function read(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setDockHidden(hidden: boolean): void {
  try {
    if (hidden) window.localStorage.setItem(KEY, "1");
    else window.localStorage.removeItem(KEY);
  } catch {
    // Storage blocked: it stays shown.
  }
  listeners.forEach((listener) => listener());
}

export function useDockHidden(): boolean {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    read,
    () => false,
  );
}
