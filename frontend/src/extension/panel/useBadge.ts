import { useEffect, useState } from "react";

import { BADGE_KEY } from "../session";

/** Whether the LinkedIn badge shows, and a switch for it; the badge's own × turns it off too. */
export function useBadge(): [boolean, () => void] {
  const [on, setOn] = useState(true);
  useEffect(() => {
    void chrome.storage.local.get(BADGE_KEY).then((stored) => setOn(stored[BADGE_KEY] !== false));
    const listener = (changes: Record<string, chrome.storage.StorageChange>) => {
      if (BADGE_KEY in changes) setOn(changes[BADGE_KEY].newValue !== false);
    };
    chrome.storage.onChanged.addListener(listener);
    return () => chrome.storage.onChanged.removeListener(listener);
  }, []);
  return [on, () => void chrome.storage.local.set({ [BADGE_KEY]: !on })];
}
