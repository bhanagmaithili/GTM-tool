import { useEffect, useRef } from "react";

import { onExpectClosed } from "./bridge";
import { draftOfExpectation } from "./expectInWatchtower";

/** Watchtower dropped an expectation (the CRM confirmed it): read the card again. One for another step is left alone; one this page doesn't know (opened before a reload) refreshes too. */
export function useExpectClosed(draftId: string, onClosed: () => void): void {
  const latest = useRef(onClosed);
  latest.current = onClosed;
  useEffect(
    () =>
      onExpectClosed((expectationId) => {
        const draft = draftOfExpectation(expectationId);
        if (!draft || draft === draftId) latest.current();
      }),
    [draftId],
  );
}
