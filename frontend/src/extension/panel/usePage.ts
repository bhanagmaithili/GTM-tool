import { useCallback, useEffect, useState } from "react";

import type { PageContext } from "../messages";

export interface CurrentPage {
  tabId: number | null;
  context: PageContext | null;
}

/** The page in the rep's current tab: what LinkedIn shows on it, or just its address and title anywhere else. */
export function usePage(): CurrentPage & { reload: () => void } {
  const [page, setPageState] = useState<CurrentPage>({ tabId: null, context: null });
  // Read again every few seconds; only a real change re-renders (and re-runs the lookup).
  const setPage = useCallback((next: CurrentPage) => {
    setPageState((current) => (JSON.stringify(current) === JSON.stringify(next) ? current : next));
  }, []);

  const read = useCallback(async () => {
    // panel.html?tab=<id> follows one tab (opened in a tab of its own, to check the panel); the side panel follows the current one.
    const pinned = Number(new URLSearchParams(window.location.search).get("tab")) || null;
    const [tab] = pinned ? [await chrome.tabs.get(pinned)] : await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (!tab?.id || !tab.url) return setPage({ tabId: tab?.id ?? null, context: null });
    const fallback: PageContext = { kind: "other", url: tab.url, title: tab.title ?? "" };
    if (!/^https:\/\/([^/]*\.)?linkedin\.com\//i.test(tab.url)) return setPage({ tabId: tab.id, context: fallback });
    try {
      const context = (await chrome.tabs.sendMessage(tab.id, { type: "page-context" })) as PageContext | undefined;
      setPage({ tabId: tab.id, context: context ?? fallback });
    } catch {
      // A LinkedIn tab opened before the extension was installed has no reader yet; reloading it adds one.
      setPage({ tabId: tab.id, context: fallback });
    }
  }, [setPage]);

  useEffect(() => {
    void read();
    const onActivated = () => void read();
    const onUpdated = (_id: number, change: { url?: string; status?: string; title?: string }) => {
      if (change.url || change.status === "complete" || change.title) void read();
    };
    chrome.tabs.onActivated.addListener(onActivated);
    chrome.tabs.onUpdated.addListener(onUpdated);
    // LinkedIn fills its heading in after the address changes; read again shortly after.
    const timer = window.setInterval(() => void read(), 2500);
    return () => {
      chrome.tabs.onActivated.removeListener(onActivated);
      chrome.tabs.onUpdated.removeListener(onUpdated);
      window.clearInterval(timer);
    };
  }, [read]);

  return { ...page, reload: () => void read() };
}
