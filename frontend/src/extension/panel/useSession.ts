import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { SESSION_KEY, writeSession, type Session } from "../session";

/** The extension's session, live: a CRM tab handing one over signs the panel in without a click. */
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
  const signOut = () => void writeSession(null);
  return { session, signOut };
}
