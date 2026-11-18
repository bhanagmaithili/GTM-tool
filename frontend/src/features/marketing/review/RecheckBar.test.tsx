import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { CheckerPanel } from "./CheckerPanel";

const piece = (extra: Record<string, unknown>) => ({ id: "p1", check_verdict: "fail", check_issues: [], ...extra }) as unknown as ContentPieceDetail;
const view = (extra: Record<string, unknown>) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CheckerPanel piece={piece(extra)} />
    </QueryClientProvider>,
  );

afterEach(() => vi.restoreAllMocks());

describe("Re-check in the Checker panel", () => {
  it("says the text was edited since the last check", () => {
    view({ check_stale: true });
    expect(screen.getByText("Edited since the last check")).toBeInTheDocument();
  });

  it("asks first because it is a paid run, and Cancel runs nothing", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    view({ can_recheck: true, check_stale: true });
    await userEvent.click(screen.getByRole("button", { name: "Re-check" }));
    expect(screen.getByText(/It is a paid run/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Re-check" })).toBeInTheDocument();
  });

  it("posts to the re-check endpoint only after the person says yes", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 200, headers: { "content-type": "application/json" } }));
    view({ can_recheck: true });
    await userEvent.click(screen.getByRole("button", { name: "Re-check" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, re-check" }));
    await waitFor(() => expect(fetchSpy).toHaveBeenCalledTimes(1));
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect(String(url)).toContain("/api/v2/content-pieces/p1/recheck");
    expect(init.method).toBe("POST");
  });

  it("shows the plain reason when a new check can't start, with no button", () => {
    view({ recheck_note: "The Checker is switched off, so this draft was not re-checked." });
    expect(screen.getByText(/The Checker is switched off/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Re-check" })).not.toBeInTheDocument();
  });

  it("shows that a check is running and offers no second press", () => {
    view({ rechecking: true, can_recheck: false });
    expect(screen.getByText("Checking now")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Re-check" })).not.toBeInTheDocument();
  });

  it("shows the error text next to the button when the request is refused", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ title: "Conflict", detail: "A check is already running." }), { status: 409, headers: { "content-type": "application/problem+json" } }));
    view({ can_recheck: true });
    await userEvent.click(screen.getByRole("button", { name: "Re-check" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, re-check" }));
    expect(await screen.findByText(/A check is already running/)).toBeInTheDocument();
  });
});
