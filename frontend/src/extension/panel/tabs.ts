/** Send the rep's tab to a LinkedIn page (a company's About tab), where the popup then reads its details. */
export function openInTab(tabId: number | null, url: string) {
  if (tabId !== null) void chrome.tabs.update(tabId, { url });
}
