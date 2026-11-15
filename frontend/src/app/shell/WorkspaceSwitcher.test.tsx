import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceSwitcher } from "./WorkspaceSwitcher";

let workspaces = ["sales", "partner"];
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { workspaces } }) }));
vi.mock("@/shared/session/preferences", () => ({ usePreference: () => [null, vi.fn()] }));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <WorkspaceSwitcher workspace="sales" />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("WorkspaceSwitcher", () => {
  it("offers Sales and Partnerships as today", () => {
    workspaces = ["sales", "partner"];
    show();
    expect(screen.getAllByRole("radio").map((el) => el.textContent)).toEqual(["Sales", "Partnerships"]);
  });

  it("offers a third option when the server lists Marketing", () => {
    workspaces = ["sales", "partner", "marketing"];
    show();
    expect(screen.getAllByRole("radio").map((el) => el.textContent)).toEqual(["Sales", "Partnerships", "Marketing"]);
  });
});
