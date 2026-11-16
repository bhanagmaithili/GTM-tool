import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MentionsCard } from "./MentionsCard";

const state = vi.hoisted(() => ({ query: {} as Record<string, unknown>, save: vi.fn(), link: vi.fn(), toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("./mentionsApi", () => ({
  useMonthlyMentions: () => state.query,
  useSaveMentions: () => ({ mutateAsync: state.save, isPending: false }),
  useLinkMention: () => ({ mutateAsync: state.link, isPending: false }),
}));
vi.mock("@/shared/ui", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/shared/ui")>()), toast: state.toast }));

const count = (kind: string, over: Record<string, unknown> = {}) => ({ kind, label: kind, value: null, source: null, locked: false, entered_by: null, ...over });
const data = {
  month: "2026-11",
  counts: [count("analyst"), count("press", { value: 4, locked: true, source: "studio scan" })],
  note: null,
  listed: [{ id: "m1", month: "2026-11", outlet: "Gartner", url: "https://g.example/a", author: null, target: null, suggested: [{ id: "t1", name: "Dana Lee", outlet: "Gartner" }] }],
};

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MentionsCard />
    </QueryClientProvider>,
  );
}

describe("MentionsCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    state.query = { isLoading: false, isError: false, data };
    state.save.mockResolvedValue({ saved: 1, skipped_synced: ["press"] });
  });

  it("shows nothing when the server refuses the role", () => {
    state.query = { isLoading: false, isError: true };
    show();
    expect(screen.queryByText(/Enter this month/)).toBeNull();
  });

  it("saves the typed count and a listed row for the chosen month", async () => {
    show();
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Outlet 1"), { target: { value: "Forrester" } });
    fireEvent.change(screen.getByLabelText("Link 1"), { target: { value: "https://f.example/x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save mentions" }));
    await waitFor(() =>
      expect(state.save).toHaveBeenCalledWith({ month: expect.stringMatching(/^\d{4}-\d{2}$/), analyst: 3, press: 4, note: null, mentions: [{ outlet: "Forrester", url: "https://f.example/x" }] }),
    );
  });

  it("locks a synced count and only suggests a target until someone links it", () => {
    show();
    expect(screen.getByDisplayValue("4")).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Link to Dana Lee?" }));
    expect(state.link).toHaveBeenCalledWith({ id: "m1", targetId: "t1" });
  });
});
