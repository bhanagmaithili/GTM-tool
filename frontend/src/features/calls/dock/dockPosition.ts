import { useCallback, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { usePreference } from "@/shared/session/preferences";

/** Where the phone sits: its bottom-left corner, in px from the window's left and bottom edges. */
export interface DockSpot {
  x: number;
  y: number;
}

export const DOCK_SPOT_KEY = "calls.dock.position";
const EDGE = 8;
// A press that moves less than this is a click (open the phone), not a drag.
const DRAG_FROM = 4;

/** Keep the whole box on screen, whatever size the window is now. */
export function clampSpot(spot: DockSpot, box: { width: number; height: number }, view: { width: number; height: number }): DockSpot {
  const x = Math.min(Math.max(spot.x, EDGE), Math.max(EDGE, view.width - box.width - EDGE));
  const y = Math.min(Math.max(spot.y, EDGE), Math.max(EDGE, view.height - box.height - EDGE));
  return { x: Math.round(x), y: Math.round(y) };
}

/**
 * The phone can be dragged anywhere (Rakesh, 4 Nov: "Drag option"), and stays where each rep left it, on every device: it's
 * their own preference on the server. Until they move it, it sits at its default (``null``).
 */
export function useDockSpot() {
  const [saved, save] = usePreference<DockSpot | null>(DOCK_SPOT_KEY, null);
  const [dragging, setDragging] = useState<DockSpot | null>(null);
  const start = useRef<{ pointer: DockSpot; spot: DockSpot; box: DOMRect; moved: boolean } | null>(null);
  const latest = useRef<DockSpot | null>(null);

  const onPointerDown = useCallback((event: ReactPointerEvent<HTMLElement>, box: HTMLElement | null) => {
    if (event.button !== 0 || !box || (event.target as HTMLElement).closest("[data-no-drag]")) return;
    const rect = box.getBoundingClientRect();
    start.current = { pointer: { x: event.clientX, y: event.clientY }, spot: { x: rect.left, y: window.innerHeight - rect.bottom }, box: rect, moved: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  }, []);

  const onPointerMove = useCallback((event: ReactPointerEvent<HTMLElement>) => {
    const from = start.current;
    if (!from) return;
    const dx = event.clientX - from.pointer.x;
    const dy = event.clientY - from.pointer.y;
    if (!from.moved && Math.hypot(dx, dy) < DRAG_FROM) return;
    from.moved = true;
    latest.current = clampSpot({ x: from.spot.x + dx, y: from.spot.y - dy }, from.box, { width: window.innerWidth, height: window.innerHeight });
    setDragging(latest.current);
  }, []);

  /** True when the press was a drag, so the caller doesn't treat it as a click. */
  const onPointerUp = useCallback(
    (event: ReactPointerEvent<HTMLElement>): boolean => {
      const from = start.current;
      start.current = null;
      if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
      if (!from?.moved) return false;
      if (latest.current) save(latest.current);
      latest.current = null;
      setDragging(null);
      return true;
    },
    [save],
  );

  return { spot: dragging ?? saved, dragging: dragging !== null, onPointerDown, onPointerMove, onPointerUp, reset: () => save(null) };
}
