import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TriggeredSteps } from "./TriggeredSteps";
import { triggeredTarget } from "./triggeredTypes";
import type { TriggeredAnswer } from "./triggeredTypes";

let answer: unknown = { lines: [] };
const requested: string[] = [];
vi.mock("@/shared/api/http", () => ({
  apiFetch: vi.fn(async (url: string) => {
    requested.push(url);
    return answer;
  }),
}));

const line = { kind: "piece", channel: "Blog articles", channel_id: "c1", state: "on_track", sentence: null } as const;
const some: TriggeredAnswer = {
  lines: [
    { ...line, key: "piece:p1", title: "Why teams switch", step: "Author review", due_on: "2026-11-20", screen: "piece", target_id: "p1" },
    { ...line, key: "slot:s1", kind: "slot", title: "March slot", step: "Topic and brief", due_on: null, screen: "plan", target_id: "s1" },
    { ...line, key: "slot:s2", kind: "slot", title: "Keywords for April", step: "Research", due_on: null, screen: "research", target_id: "s2" },
  ],
};

function renderIt() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TriggeredSteps />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("TriggeredSteps", () => {
  beforeEach(() => {
    requested.length = 0;
    answer = { lines: [] };
  });

  it("shows nothing at all when there are no lines (flag off)", async () => {
    const { container } = renderIt();
    await vi.waitFor(() => expect(requested.some((u) => u.startsWith("/api/v2/content-myday/items?tz="))).toBe(true));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows nothing when the answer is not the lines shape", async () => {
    answer = { tab: "my_day", items: [{ title: "old row" }] };
    const { container } = renderIt();
    await vi.waitFor(() => expect(requested.length).toBeGreaterThan(0));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows one line per piece or slot with its channel, step and the button that opens its screen", async () => {
    answer = some;
    renderIt();
    expect(await screen.findByText("Why teams switch")).toBeInTheDocument();
    expect(screen.getByText(/Blog articles · Author review/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the piece" })).toHaveAttribute("href", "/marketing/pieces/p1");
    expect(screen.getByRole("link", { name: "Open in Plan" })).toHaveAttribute("href", "/marketing/content/plan?tab=plan&slot=s1");
    expect(screen.getByRole("link", { name: "Open in Research" })).toHaveAttribute("href", "/marketing/content/plan?tab=research&slot=s2");
    expect(screen.getAllByText("No date")).toHaveLength(2);
  });

  it("shows a Needs attention line with its reason and opens the new piece page", async () => {
    answer = { lines: [{ ...line, key: "piece:p9", title: "Pillar draft", step: "Needs attention", sentence: "Needs attention: the draft had no title. Open the piece to fix the brief or write it yourself.", due_on: null, screen: "piece_new", target_id: "p9" }] };
    renderIt();
    expect(await screen.findByText(/Needs attention: the draft had no title/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the piece" })).toHaveAttribute("href", "/marketing/pieces/p9");
  });

  it("maps each screen to its path", () => {
    expect(triggeredTarget({ screen: "piece", target_id: "x" })).toBe("/marketing/pieces/x"); // never the old Review & send
  });

  it("opens a new-flow piece's hand-over line on the new piece page, whoever holds it", () => {
    for (const step of ["Author review", "Approval", "Publish"]) {
      expect(triggeredTarget({ screen: "piece_new", target_id: "p9" }), step).toBe("/marketing/pieces/p9");
    }
  });

  it("tags a TEST-titled new-flow piece with a small Test label", async () => {
    answer = { lines: [{ ...line, key: "piece:t", title: "TEST share kit", step: "Approval", due_on: null, screen: "piece_new", target_id: "t", is_test: true }] };
    renderIt();
    expect(await screen.findByText("TEST share kit")).toBeTruthy();
    expect(screen.getByText("Test")).toBeTruthy();
  });
});
