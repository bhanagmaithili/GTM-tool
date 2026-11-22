import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FramerDraft } from "./FramerDraft";
import type { FramerView } from "./publishApi";

const ASK = "This writes a DRAFT item in Framer. Nothing goes live.";
const base: FramerView = { state: "none", item_id: null, words: null, ready: true, can_put: true, again: false, ask: ASK };

function show(framer: FramerView) {
  return render(<QueryClientProvider client={new QueryClient()}><FramerDraft pieceId="p1" framer={framer} /></QueryClientProvider>);
}

afterEach(() => vi.restoreAllMocks());

describe("FramerDraft", () => {
  it("asks first, then writes once, and nothing is sent before the yes", async () => {
    const fetched = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ...base, state: "draft" }), { status: 200, headers: { "content-type": "application/json" } }));
    show(base);
    fireEvent.click(screen.getByRole("button", { name: "Put it in Framer as a draft" }));
    expect(screen.getByText(ASK)).toBeTruthy();
    expect(fetched).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole("button", { name: "Put it in Framer as a draft" }).slice(-1)[0]!);
    await waitFor(() => expect(fetched).toHaveBeenCalledTimes(1));
    const [url, init] = fetched.mock.calls[0];
    expect(String(url)).toContain("/api/v2/content-publish/p1/framer-draft");
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ confirmed: true });
  });

  it("Cancel sends nothing", () => {
    const fetched = vi.spyOn(globalThis, "fetch");
    show(base);
    fireEvent.click(screen.getByRole("button", { name: "Put it in Framer as a draft" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(fetched).not.toHaveBeenCalled();
  });

  it("shows Draft in Framer, not live with the item id and an Update button", () => {
    show({ ...base, state: "draft", item_id: "item-7", words: "Draft in Framer, not live", again: true });
    expect(screen.getByText("Draft in Framer, not live")).toBeTruthy();
    expect(screen.getByText("Item item-7")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Update the draft in Framer" })).toBeTruthy();
  });

  it("says why there is no button: no package, or not its author", () => {
    const { unmount } = show({ ...base, ready: false, can_put: false });
    expect(screen.getByText(/no package from the agent yet/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    unmount();
    show({ ...base, can_put: false });
    expect(screen.getByText("Only its author or an admin can put it in Framer.")).toBeTruthy();
  });

  it("a live page shows Live and no button", () => {
    show({ ...base, state: "live", can_put: false });
    expect(screen.getByText("Live on the website")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
