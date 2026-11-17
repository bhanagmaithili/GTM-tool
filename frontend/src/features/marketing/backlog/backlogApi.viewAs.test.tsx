import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useBacklogChannels, useSuggestStatus } from "./backlogApi";

const auth = vi.hoisted(() => ({ user: { id: "rakesh" } as { id: string } | null }));
vi.mock("@/shared/session/auth", () => ({ useAuth: () => ({ user: auth.user }) }));
const get = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api/http", () => ({ apiFetch: get }));

function Probe() {
  const status = useSuggestStatus();
  const channels = useBacklogChannels();
  return <p data-testid="p">{`${status.data?.message ?? "?"}|${channels.data?.[0]?.name ?? "?"}`}</p>;
}
const show = (client: QueryClient) => (
  <QueryClientProvider client={client}>
    <Probe />
  </QueryClientProvider>
);

describe("Backlog answers follow the person being viewed", () => {
  beforeEach(() => {
    auth.user = { id: "rakesh" };
    get.mockReset().mockImplementation(async (url: string) => {
      const who = auth.user?.id;
      return url.endsWith("/suggest-status") ? { ready: true, message: `ready-for-${who}` } : [{ name: `channel-for-${who}`, can_manage: who === "harika" }];
    });
  });

  it("asks again, and never shows the last person's answer, when view-as switches", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const view = render(show(client));
    await waitFor(() => expect(screen.getByTestId("p")).toHaveTextContent("ready-for-rakesh|channel-for-rakesh"));
    auth.user = { id: "harika" };
    view.rerender(show(client));
    expect(screen.getByTestId("p")).toHaveTextContent("?|?"); // not Rakesh's cached answer
    await waitFor(() => expect(screen.getByTestId("p")).toHaveTextContent("ready-for-harika|channel-for-harika"));
    expect(get).toHaveBeenCalledTimes(4);
  });

  it("keeps an answer fresh for 10 seconds at most and refetches on focus", () => {
    const client = new QueryClient();
    render(show(client));
    const queries = client.getQueryCache().getAll();
    expect(queries).toHaveLength(2);
    for (const q of queries) {
      expect(q.queryKey).toContain("rakesh");
      const opts = q.options as { staleTime?: number; refetchOnWindowFocus?: boolean };
      expect(opts.staleTime).toBeLessThanOrEqual(10_000);
      expect(opts.refetchOnWindowFocus).toBe(true);
    }
  });
});
