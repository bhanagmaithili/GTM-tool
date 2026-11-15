import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { WorkspacePage } from "./workspaceRoutes";

let workspaces = ["sales"];
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { workspaces } }) }));

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/my-day" element={<p>Sales My day</p>} />
        <Route path="/marketing" element={<WorkspacePage workspace="marketing"><p>Marketing dashboard</p></WorkspacePage>} />
        <Route path="/marketing/inbound" element={<WorkspacePage workspace="marketing"><p>Marketing inbox</p></WorkspacePage>} />
      </Routes>
    </MemoryRouter>,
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
});
