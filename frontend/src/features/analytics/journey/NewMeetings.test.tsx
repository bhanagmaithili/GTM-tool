import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import type { AnalyticsScope } from "../useAnalyticsScope";
import { ActivityView } from "./ActivityView";
import { MyNumbers } from "./MyNumbers";

const h = vi.hoisted(() => ({ activity: null as unknown, mine: null as unknown, rows: vi.fn() }));

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsActivity: () => ({ data: h.activity }),
  useGetAnalyticsMine: () => ({ data: h.mine }),
}));
vi.mock("@/shared/api/legacyDrilldowns", () => ({ activityRows: h.rows }));
vi.mock("./CampaignCard", () => ({ CampaignCard: () => null }));
vi.mock("../campaigns/CampaignsTab", () => ({ CampaignsTab: () => null }));

const person = (id: string, name: string, role: string, numbers: Record<string, number | Record<string, number>> = {}) => ({
  id, name, role, reached: 0, responded: 0, positive: 0, negative: 0, calls: 0, connected: 0, emails: 0, linkedin: 0, accepted: 0, meetings: 0, new_meetings: 0, booked: 0, demos: 0, qualified: 0, overdue: 0, drafts: 0, ...numbers,
});

const scope: AnalyticsScope = { windowDays: 7, from: "", to: "", reps: [], geo: [] };

function show(page: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>
        <MemoryRouter>{page}</MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

const table = (heading: string) => within(screen.getByText(heading).closest("[class*='min-w-0']") as HTMLElement);

const tile = () => screen.getByText("New meetings").parentElement?.parentElement as HTMLElement;

const mine = (role: string, activity: ReturnType<typeof person>) => ({
  role, activity, targets: { demos_booked: 5, demos_done: 3, emails_sent: 150 }, steps: [], waiting: [], deals: [], attainment: null, accounts: 0, accounts_parked: 0, accounts_with_deal: 0, people: 0, people_mailable: 0, people_verified: 0, people_phone: 0,
});

describe("New meetings", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    h.rows.mockResolvedValue({ rows: [], has_more: false, offset: 0, limit: 50 });
    h.activity = {
      sdrs: [person("s", "Sam", "sdr", { booked: 4 })],
      aes: [person("a", "Ada", "ae", { new_meetings: 2, outreach: { booked: 9, in_period: 4 } }), person("b", "Ben", "ae", { new_meetings: 0, outreach: { booked: 3, in_period: 1 } })],
      others: [person("o", "Olive", "admin", { meetings: 1 })],
      no_rep: { emails: 0, calls: 0, linkedin: 0 },
      sdr_targets: {},
      ae_targets: {},
      campaign: {},
    };
  });

  it("sits beside Meetings booked on the AE table alone, adds up, and opens its own list", async () => {
    show(<ActivityView scope={scope} />);

    const aes = table("AEs");
    const header = within(aes.getAllByRole("row")[0]).getAllByRole("columnheader").map((cell) => cell.textContent);
    expect(header.indexOf("New meetings")).toBe(header.indexOf("Meetings booked") - 1);
    const rows = aes.getAllByRole("row");
    const total = within(rows[rows.length - 1]).getAllByRole("cell").map((cell) => cell.textContent);
    expect(total[header.indexOf("New meetings") - 1]).toBe("2");
    expect(total[header.indexOf("Meetings booked") - 1]).toBe("12");
    expect(table("SDRs").queryByText("New meetings")).toBeNull();
    expect(table("Also selling").queryByText("New meetings")).toBeNull();

    await userEvent.click(within(aes.getByRole("row", { name: /Ada/ })).getByRole("button", { name: "2" }));
    expect(await screen.findByRole("dialog", { name: "New meetings" })).toBeInTheDocument();
    expect(h.rows).toHaveBeenCalledWith("ae_new_meetings", "a", scope, 0);
  });

  it("shows an AE the same number on their own page, against the booked target in a week's view", () => {
    h.mine = mine("ae", person("a", "Ada", "ae", { new_meetings: 2, meetings: 9, demos: 1 }));
    show(<MyNumbers scope={scope} />);
    expect(tile()).toHaveTextContent("2");
    expect(tile()).toHaveTextContent("Weekly target 5");
    expect(screen.getByText("Demos held")).toBeInTheDocument();
  });

  it("drops the weekly target outside a week", () => {
    h.mine = mine("ae", person("a", "Ada", "ae", { new_meetings: 2 }));
    show(<MyNumbers scope={{ ...scope, windowDays: 30 }} />);
    expect(tile()).not.toHaveTextContent("Weekly target");
  });

  it("isn't on an SDR's page", () => {
    h.mine = mine("sdr", person("s", "Sam", "sdr", { booked: 4 }));
    show(<MyNumbers scope={scope} />);
    expect(screen.queryByText("New meetings")).toBeNull();
    expect(screen.getByText("Meetings booked")).toBeInTheDocument();
  });
});
