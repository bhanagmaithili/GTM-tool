import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { useAnalyticsScope } from "../useAnalyticsScope";
import { CampaignsTab } from "./CampaignsTab";

const row = (over: Record<string, unknown>) => ({
  key: "all",
  label: "Q4 CHRO",
  detail: null,
  sent: 120,
  replies: 9,
  positive: 4,
  negative: 2,
  other: 3,
  meetings: 2,
  meetings_at_account: 0,
  dials: 0,
  connected: 0,
  uses_calls: false,
  ...over,
});
const note = { replies: 9, classified: 6, meeting_window_days: 60, min_for_a_rate: 20 };
const line = (key: string, label: string, over: Record<string, unknown> = {}) =>
  row({ key, label, channel: "email", note: null, reps: [], other: 0, ...over });
/** What the server sends for one open row: email by two reps, and calls with a note. */
const channels = (rowKey: string, repLevel: boolean) => [
  line(`${rowKey}|ch:email`, "Email", {
    sent: 80,
    positive: 3,
    answered: ["2 · reached by email / answered by call"],
    reps: repLevel
      ? [
          line(`${rowKey}|ch:email|by:u1`, "Ada", { sent: 50, positive: 1 }),
          line(`${rowKey}|ch:email|by:u2`, "Bo", { sent: 30, positive: 2 }),
        ]
      : [],
  }),
  line(`${rowKey}|ch:call`, "Call", { channel: "call", sent: 40, positive: 1, note: "3 connected" }),
];

const asked = vi.fn();
const people = vi.fn();
const server = { repLevel: true };

vi.mock("@/shared/api/generated/analytics/analytics", () => ({
  useGetAnalyticsCampaignFunnel: () => ({
    data: {
      campaigns: [row({ key: "c1", id: "c1", active: 5 }), row({ key: "c2", id: "c2", label: "Q4 CFO", active: 1 })],
      total: row({ label: "All campaigns" }),
      note,
    },
    isLoading: false,
    error: null,
  }),
  useGetAnalyticsCampaignDetail: () => ({
    data: {
      id: "c1",
      name: "Q4 CHRO",
      total: row({}),
      steps: [row({ key: "step:1:email:", label: "Step 1", detail: "Email" })],
      reps: [row({ key: "rep:u1:email", label: "Ada", detail: "Email" })],
      note,
    },
    isLoading: false,
    error: null,
  }),
  useGetAnalyticsCampaignBreakup: (params: { parent: string[] }, options: { query: { enabled: boolean } }) => {
    if (!options.query.enabled) return { data: undefined, isFetching: false };
    asked(params);
    return {
      data: {
        rep_level: server.repLevel,
        breakups: params.parent.map((parent) => ({
          parent,
          channels: channels(parent.slice(parent.indexOf("~") + 1), server.repLevel),
        })),
      },
      isFetching: false,
    };
  },
  useGetAnalyticsCampaignPeople: (...args: unknown[]) => {
    people(...args);
    return { data: { total: 0, people: [] }, isLoading: false, error: null };
  },
}));

function Tab() {
  const { scope, update } = useAnalyticsScope();
  return (
    <>
      <button type="button" onClick={() => update({ windowDays: 30 })}>
        One month
      </button>
      <output aria-label="search">{decodeURIComponent(useLocation().search)}</output>
      <CampaignsTab scope={scope} />
    </>
  );
}

function show(at = "/") {
  render(
    <TooltipProvider>
      <MemoryRouter initialEntries={[at]}>
        <Tab />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

const chevron = (name: string) => screen.getByRole("button", { name });
const search = () => screen.getByLabelText("search").textContent;
const lineRow = (name: string) => screen.getByRole("rowheader", { name: new RegExp(`^${name}`) }).closest("tr")!;

describe("a funnel row opened by channel, then by rep", () => {
  beforeEach(() => {
    asked.mockClear();
    people.mockClear();
    server.repLevel = true;
  });

  it("asks for nothing while every row is closed", () => {
    show();
    expect(asked).not.toHaveBeenCalled();
    expect(chevron("Open Q4 CHRO by channel")).toHaveAttribute("aria-expanded", "false");
    expect(chevron("Open Q4 CHRO by channel")).toHaveAttribute("data-tour", "funnel-breakup");
    expect(chevron("Open Q4 CFO by channel")).not.toHaveAttribute("data-tour");
    expect(screen.queryByText("Email")).not.toBeInTheDocument();
  });

  it("opens a row into its channels, with the channel's note under its name", async () => {
    show();
    await userEvent.click(chevron("Open Q4 CHRO by channel"));
    expect(asked).toHaveBeenLastCalledWith(expect.objectContaining({ parent: ["c1~all"], window_days: 7 }));
    expect(chevron("Open Q4 CHRO by channel")).toHaveAttribute("aria-expanded", "true");
    expect(within(lineRow("Email")).getByText("80")).toBeInTheDocument();
    expect(within(lineRow("Call")).getByText("3 connected")).toBeInTheDocument();
    expect(within(lineRow("Email")).getByText("2 · reached by email / answered by call")).toBeInTheDocument();
    expect(search()).toBe("?open=c1~all");
  });

  it("opens a channel into its reps, and one request covers every open row", async () => {
    show();
    await userEvent.click(chevron("Open Q4 CHRO by channel"));
    expect(screen.queryByText("Ada")).not.toBeInTheDocument();
    await userEvent.click(chevron("Open Email by rep"));
    expect(within(lineRow("Ada")).getByText("50")).toBeInTheDocument();
    expect(within(lineRow("Bo")).getByText("30")).toBeInTheDocument();
    expect(search()).toBe("?open=c1~all,c1~all|ch:email");
    // Calls have no reps here, so nothing to open.
    expect(screen.queryByRole("button", { name: "Open Call by rep" })).not.toBeInTheDocument();
    await userEvent.click(chevron("Open All campaigns by channel"));
    expect(asked).toHaveBeenLastCalledWith(expect.objectContaining({ parent: ["all~all", "c1~all"] }));
    // Closing the row closes the channel under it.
    await userEvent.click(chevron("Open Q4 CHRO by channel"));
    expect(search()).toBe("?open=all~all");
  });

  it("shows channels only to someone who only sees their own campaigns", async () => {
    server.repLevel = false;
    show();
    await userEvent.click(chevron("Open Q4 CHRO by channel"));
    expect(lineRow("Email")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open Email by rep" })).not.toBeInTheDocument();
  });

  it("opens the people behind a number on a line with the line's own key", async () => {
    show("/?open=c1~all,c1~all%7Cch%3Aemail");
    await userEvent.click(within(lineRow("Email")).getByRole("button", { name: "3" }));
    expect(people).toHaveBeenLastCalledWith("c1", expect.objectContaining({ measure: "positive", key: "all|ch:email" }));
    expect(screen.getByText("Positive replies · Q4 CHRO · Email")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(lineRow("Bo")).getByRole("button", { name: "30" }));
    expect(people).toHaveBeenLastCalledWith("c1", expect.objectContaining({ measure: "sent", key: "all|ch:email|by:u2" }));
    expect(screen.getByText("Sent to · Q4 CHRO · Email · Bo")).toBeInTheDocument();
  });

  it("keeps the numbers plain on the lines under all campaigns", async () => {
    show("/?open=all~all");
    expect(within(lineRow("Email")).getByText("80")).toBeInTheDocument();
    expect(within(lineRow("Email")).queryByRole("button", { name: "80" })).not.toBeInTheDocument();
  });

  it("expands and collapses every row of the table", async () => {
    show();
    expect(screen.getByRole("button", { name: "Collapse all" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(asked).toHaveBeenLastCalledWith(expect.objectContaining({ parent: ["all~all", "c1~all", "c2~all"] }));
    expect(screen.getAllByRole("rowheader", { name: /^Email/ })).toHaveLength(3);
    await userEvent.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(screen.queryByText("Email")).not.toBeInTheDocument();
    expect(search()).toBe("");
  });

  it("keeps the open rows and the picked campaign through a period change", async () => {
    show("/?campaign=c1&open=c1~step%3A1%3Aemail%3A");
    expect(asked).toHaveBeenLastCalledWith(expect.objectContaining({ parent: ["c1~step:1:email:"], window_days: 7 }));
    await userEvent.click(screen.getByRole("button", { name: "One month" }));
    expect(asked).toHaveBeenLastCalledWith(expect.objectContaining({ parent: ["c1~step:1:email:"], window_days: 30 }));
    expect(search()).toBe("?window=30&campaign=c1&open=c1~step:1:email:");
    expect(chevron("Open Step 1 · Email by channel")).toHaveAttribute("aria-expanded", "true");
    // The table by rep and channel is already one rep and one channel: nothing to open.
    expect(screen.queryByRole("button", { name: "Open Ada · Email by channel" })).not.toBeInTheDocument();
    await userEvent.click(within(lineRow("Call")).getByRole("button", { name: "40" }));
    expect(people).toHaveBeenLastCalledWith("c1", expect.objectContaining({ measure: "sent", key: "step:1:email:|ch:call" }));
  });
});
