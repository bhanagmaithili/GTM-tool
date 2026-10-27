import { createContext, useContext } from "react";

import type { PageContext } from "@/shared/api/generated/model";
import type { Ask, LiveTurn } from "./types";

export interface ZippyState {
  open: boolean;
  setOpen: (open: boolean) => void;
  view: "chat" | "history";
  setView: (view: "chat" | "history") => void;
  threadId: string | null;
  openThread: (id: string | null) => void;
  live: LiveTurn | null;
  busy: boolean;
  ask: (ask: Ask) => void;
  stop: () => void;
  /** The record on screen, which Zippy takes as "this". */
  page: PageContext | null;
}

export const ZippyContext = createContext<ZippyState | null>(null);

/** Zippy's panel and conversation, from anywhere inside the app. */
export function useZippy(): ZippyState {
  const value = useContext(ZippyContext);
  if (!value) throw new Error("useZippy needs a ZippyProvider above it");
  return value;
}
