import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { HubTabs } from "./HubTabs";

let role = "marketing";
vi.mock("@/shared/session/me", () => ({ useMe: () => ({ data: { role, capabilities: [] } }) }));
vi.mock("./useMarketingMenu", () => ({ useMarketingMenu: () => null }));
vi.mock("@/shared/session/can", () => ({ meCan: () => true }));
vi.mock("@/shared/api/generated/community/community", () => ({ useListCommunityCards: () => ({ data: [] }) }));
vi.mock("@/shared/api/generated/intent/intent", () => ({ useListMarketingSignals: () => ({ data: [] }) }));

const strip = (url: string) => render(<MemoryRouter initialEntries={[url]}><HubTabs /></MemoryRouter>);

describe("the My day tab strip", () => {
  it("is My day, Upcoming and Done for everyone but leaders, with no Team and no Tasks", () => {
    role = "marketing";
    strip("/marketing/my-day?tab=team");
    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual(["My day", "Upcoming", "Done"]);
    expect(screen.getByRole("link", { name: "My day" })).toHaveAttribute("aria-current", "page");
  });
  it.each(["marketing_head", "admin"])("adds Team for %s and lights it on ?tab=team", (r) => {
    role = r;
    strip("/marketing/my-day?tab=team");
    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual(["My day", "Upcoming", "Done", "Team"]);
    expect(screen.getByRole("link", { name: "Team" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "My day" })).not.toHaveAttribute("aria-current");
  });
});
