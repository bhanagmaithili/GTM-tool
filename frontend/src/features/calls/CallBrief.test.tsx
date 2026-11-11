import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ProspectDetail } from "@/shared/api/generated/model";
import { CallBrief } from "./CallBrief";

const api = vi.hoisted(() => ({ brief: vi.fn() }));
vi.mock("@/shared/api/generated/calls/calls", () => ({
  useGetCallBrief: api.brief,
  useListCalls: () => ({ data: { items: [], stats: { total: 0 } } }),
}));
vi.mock("./CallPrep", () => ({ CallPrep: () => null }));

const prospect = {
  id: "p1",
  account: { id: "a1", name: "Descartes" },
} as unknown as ProspectDetail;
const show = (brief: object) => {
  api.brief.mockReturnValue({
    data: {
      signals: [],
      talking_points: [],
      objections: [],
      campaign: { emails_sent: 0, step: null },
      ...brief,
    },
    isLoading: false,
  });
  render(
    <MemoryRouter>
      <CallBrief prospect={prospect} options={undefined} now={new Date()} />
    </MemoryRouter>,
  );
};

describe("the account at the top of the call brief", () => {
  beforeEach(() => api.brief.mockReset());

  it("shows the industry, what they do and the potential angle", () => {
    show({
      industry: "Supply chain software",
      employees: 1500,
      account_summary: "Software for shippers.",
      account_angle: "Implementation backlog",
    });
    expect(screen.getByText("About Descartes")).toBeTruthy();
    expect(
      screen.getByText("Supply chain software · 1,500 people"),
    ).toBeTruthy();
    expect(screen.getByText("Software for shippers.")).toBeTruthy();
    expect(screen.getByText("Implementation backlog")).toBeTruthy();
    expect(screen.getByText("Potential angle")).toBeTruthy();
  });

  it("leaves out a part that is empty, and says so when there is nothing at all", () => {
    show({ account_summary: "Software for shippers." });
    expect(screen.queryByText("Potential angle")).toBeNull();
  });

  it("with nothing on file it says so and links to the account", () => {
    show({});
    expect(
      screen.getByText(/Nothing on file about Descartes yet/),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Open the account" })
        .getAttribute("href"),
    ).toBe("/accounts/a1");
  });
});
