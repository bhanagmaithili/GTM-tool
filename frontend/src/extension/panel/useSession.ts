import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { SESSION_KEY, type Session } from "../session";

/** The extension's session, live: it follows the CRM, so signing in or out there changes it here without a click. */
export function useSession(initial: Session | null) {
  const [session, setSession] = useState(initial);
  const queryClient = useQueryClient();
  useEffect(() => {
    const listener = (changes: Record<string, chrome.storage.StorageChange>) => {
      if (!(SESSION_KEY in changes)) return;
      const next = (changes[SESSION_KEY].newValue as Session | undefined) ?? null;
      setSession((current) => {
        // Someone else signed in: nothing of the last person's stays on screen.
        if (current?.user.id !== next?.user.id) queryClient.clear();
        return next;
      });
    };
    chrome.storage.onChanged.addListener(listener);
    return () => chrome.storage.onChanged.removeListener(listener);
  }, [queryClient]);
  return { session };
}
