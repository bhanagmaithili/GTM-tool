import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useMarketingDetails, useMarketingTitle } from "./useMarketingDetails";

const api = vi.hoisted(() => ({ apiFetch: vi.fn() }));
vi.mock("@/shared/api/http", async (original) => ({ ...(await original<typeof import("@/shared/api/http")>()), apiFetch: api.apiFetch }));

const wrapper = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>;

describe("Marketing drawer Details", () => {
  it("shows the server's plain text from the Marketing endpoint, not the stored description", async () => {
    api.apiFetch.mockResolvedValue({ details: "Four facts exist." });
    const { result } = renderHook(() => useMarketingDetails("t1"), { wrapper });
    await waitFor(() => expect(result.current).toBe("Four facts exist."));
    expect(api.apiFetch).toHaveBeenCalledWith("/api/v2/marketing/my-day/tasks/t1/details");
  });
  it("is null (no block text) when nothing readable is left, and asks nothing without a task", async () => {
    api.apiFetch.mockReset();
    api.apiFetch.mockResolvedValue({ details: null });
    const { result } = renderHook(() => useMarketingDetails("t2"), { wrapper });
    await waitFor(() => expect(api.apiFetch).toHaveBeenCalled());
    expect(result.current).toBeNull();
    api.apiFetch.mockClear();
    renderHook(() => useMarketingDetails(null), { wrapper });
    expect(api.apiFetch).not.toHaveBeenCalled();
  });
  it("gives the drawer the server's title (the My day row's words), null until it arrives", async () => {
    api.apiFetch.mockReset();
    api.apiFetch.mockResolvedValue({ details: null, title: "Approve the listed items" });
    const { result } = renderHook(() => useMarketingTitle("t3"), { wrapper });
    expect(result.current).toBeNull();
    await waitFor(() => expect(result.current).toBe("Approve the listed items"));
  });
});
