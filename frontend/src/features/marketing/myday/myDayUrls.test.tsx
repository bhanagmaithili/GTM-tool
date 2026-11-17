import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn(async () => ({ items: [], team: [] }));
vi.mock("@/shared/api/http", () => ({ apiFetch: (url: string) => apiFetch(url) }));

import { useMyDayTab } from "./teamTypes";
import { useMarketingMyDay } from "./useMarketingMyDay";

const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;

describe("My day requests", () => {
  it.each(["done", "team"] as const)("the %s tab asks /api/v2/marketing/my-day?tab=%s", async (tab) => {
    apiFetch.mockClear();
    renderHook(() => useMyDayTab(tab), { wrapper });
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect((apiFetch.mock.calls[0] as unknown as [string])[0]).toMatch(new RegExp(`^/api/v2/marketing/my-day\\?tab=${tab}&tz=`));
  });
  it("the list asks the same prefix and carries the tag", async () => {
    apiFetch.mockClear();
    renderHook(() => useMarketingMyDay("upcoming", "lead", "UTC"), { wrapper });
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect((apiFetch.mock.calls[0] as unknown as [string])[0]).toBe("/api/v2/marketing/my-day?tab=upcoming&tz=UTC&tag=lead");
  });
});
