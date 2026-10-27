// Account Sourcing and Prospecting remember their filters (and page) in
// localStorage. Marketing Inbound reuses those same screens, so it needs its
// own saved entry — otherwise a filter or page left on one side (say page 2 of
// regular Account Sourcing) is restored on the other and the list looks empty.
export function scopedFilterKey(base: string): string {
  const inMarketing = typeof window !== "undefined" && window.location.pathname.startsWith("/marketing-inbound");
  return inMarketing ? `${base}.marketing` : base;
}
