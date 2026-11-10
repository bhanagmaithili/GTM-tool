import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { noCampaignParts } from "./noCampaign";
import type { ItemOf } from "../types";

const item = (none_yet: number, not_enrolled: number, workspace = "sales") => ({ id: "no_campaign:x", kind: "no_campaign", source: { workspace, none_yet, not_enrolled } }) as unknown as ItemOf<"no_campaign">;

describe("Accounts with no campaign yet", () => {
  it("counts them, and starts campaigns first when some have prospects", () => {
    const parts = noCampaignParts(item(4, 6));
    expect(parts.title).toBe("10 accounts have no campaign yet");
    expect(parts.subtitle).toBe("6 with prospects, nobody enrolled · 4 with no prospects yet. Not parked, held or on a live deal.");
    render(<MemoryRouter>{parts.primary?.("primary")}</MemoryRouter>);
    expect(screen.getByRole("link", { name: "Start campaigns" })).toHaveAttribute("href", "/accounts?mine=1&outreach=idle&pmin=1");
  });

  it("goes to Find prospects when none of them has anyone yet, and to Partnerships' list there", () => {
    render(<MemoryRouter>{noCampaignParts(item(3, 0)).primary?.("primary")}</MemoryRouter>);
    expect(screen.getByRole("link", { name: "Find prospects" })).toHaveAttribute("href", "/accounts?mine=1&outreach=idle&pmax=0");
    render(<MemoryRouter>{noCampaignParts(item(0, 2, "partner")).primary?.("primary")}</MemoryRouter>);
    expect(screen.getByRole("link", { name: "Start campaigns" })).toHaveAttribute("href", "/partners/accounts?no_campaign=1&mine=1");
  });
});
