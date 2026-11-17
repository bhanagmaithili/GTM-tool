import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { WorkspacePage } from "./workspaceRoutes";

let workspaces = ["sales"];
let communityRows: unknown[] = [];
vi.mock("@/shared/session/me", () => ({
  useMe: () => ({
    data: { workspaces, role: "admin", is_admin: true, capabilities: [] },
  }),
}));
vi.mock("@/shared/api/generated/community/community", () => ({
  useListCommunityCards: () => ({ data: communityRows }),
}));
vi.mock("@/shared/api/generated/intent/intent", () => ({
  useListMarketingSignals: () => ({ data: [] }),
}));

const open = (path: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/my-day" element={<p>Sales My day</p>} />
          <Route
            path="/marketing"
            element={
              <WorkspacePage workspace="marketing">
                <p>Marketing dashboard</p>
              </WorkspacePage>
            }
          />
          <Route
            path="/marketing/inbound"
            element={
              <WorkspacePage workspace="marketing">
                <p>Marketing inbox</p>
              </WorkspacePage>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("the Marketing workspace routes", () => {
  it("send someone without Marketing offered back to Sales", () => {
    workspaces = ["sales", "partner"];
    open("/marketing");
    expect(screen.getByText("Sales My day")).toBeTruthy();
    expect(screen.queryByText("Marketing dashboard")).toBeNull();
  });

  it("send the inbox away too", () => {
    workspaces = ["sales"];
    open("/marketing/inbound");
    expect(screen.getByText("Sales My day")).toBeTruthy();
  });

  it("open for someone Marketing is offered to", () => {
    workspaces = ["sales", "marketing"];
    open("/marketing");
    expect(screen.getByText("Marketing dashboard")).toBeTruthy();
    open("/marketing/inbound");
    expect(screen.getByText("Marketing inbox")).toBeTruthy();
  });

  it("shows no tab strip on Leads while both feeds are empty: Inbox alone is not a choice", () => {
    workspaces = ["sales", "marketing"];
    communityRows = [];
    open("/marketing/inbound");
    expect(screen.queryByRole("navigation", { name: "Leads" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Community" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Replies" })).toBeNull();
  });

  it("shows the Community tab when that feed has a card", () => {
    workspaces = ["sales", "marketing"];
    communityRows = [{ id: "c1" }];
    open("/marketing/inbound");
    expect(screen.getByRole("link", { name: "Community" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Inbox" })).toBeTruthy();
    communityRows = [];
  });
});
