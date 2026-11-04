/*
 * How the Call button reaches the docked Aircall phone without prop drilling (the old softphone used window.__aircallDial).
 * The dock registers itself while it's mounted; with no dock, calls go the way they did before it.
 */

export interface DockHandle {
  signedIn: () => boolean;
  open: () => void;
  /** Resolves once the rep is signed in to Aircall in the dock, or false after the wait. */
  whenSignedIn: (ms: number) => Promise<boolean>;
  /** Asks the dock to dial: false when it couldn't (signed out, already on a call). Aircall's call id follows when the call starts. */
  dial: (phone: string, onCallId: (callId: string) => void) => Promise<boolean>;
}

let current: DockHandle | null = null;

export function registerDock(handle: DockHandle | null): void {
  current = handle;
}

export function dock(): DockHandle | null {
  return current;
}

/** The same number, whatever its formatting: +44 20 7946 0001 and 442079460001. */
export function sameNumber(a: string | null | undefined, b: string | null | undefined): boolean {
  const left = (a ?? "").replace(/\D/g, "").slice(-10);
  return left.length >= 7 && left === (b ?? "").replace(/\D/g, "").slice(-10);
}
