import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { SharedHubPage, WorkspacePage } from "./workspaceRoutes";

let workspaces = ["sales"];
let person = { role: "admin", is_admin: true, capabilities: [] as string[], home_workspace: "marketing" };
vi.mock("@/shared/session/me", () => ({
  useMe: () => ({
    data: { workspaces, ...person },
  }),
}));

const open = (path: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/my-day" element={<p>Sales My day</p>} />
          <Route path="/events" element={<SharedHubPage><p>Events list</p></SharedHubPage>} />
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

  it("always shows Inbox, Replies and Community on Leads: an empty feed shows its empty page, never a missing way in", () => {
    workspaces = ["sales", "marketing"];
    open("/marketing/inbound");
    for (const name of ["Inbox", "Replies", "Community"]) expect(screen.getByRole("link", { name })).toBeTruthy();
  });

  it("shows the Approvals and Spend tabs on Events to event managers and Booth capture to people who capture, and none of them to anyone else", () => {
    workspaces = ["sales", "marketing"];
    person = { role: "marketing", is_admin: false, capabilities: ["marketing_workspace", "manage_events", "work_event_leads"], home_workspace: "marketing" };
    open("/events");
    for (const name of ["Events", "Approvals", "Spend", "Booth capture"]) expect(screen.getByRole("link", { name })).toBeTruthy();
    cleanup();
    person = { role: "marketing", is_admin: false, capabilities: ["marketing_workspace"], home_workspace: "marketing" };
    open("/events");
    expect(screen.queryByRole("link", { name: "Approvals" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Spend" })).toBeNull();
    person = { role: "admin", is_admin: true, capabilities: [], home_workspace: "marketing" };
  });
});
