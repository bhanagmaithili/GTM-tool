import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { EngagementDetail, EngagementTouch } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { EngagementChip } from "./EngagementChip";
import { EngagementPanel } from "./EngagementPanel";
import { ENGAGEMENT_STATES, stateRules, stateTone } from "./states";

// The chart is the analytics one, held to its own tests; here it only has to be there.
vi.mock("@/features/analytics/charts/ColumnChart", () => ({ ColumnChart: () => <div data-testid="weekly-chart" /> }));

const NOW = new Date("2026-10-28T12:00:00Z");

const touch = (side: "rep" | "client", label: string, at: string, extra: Partial<EngagementTouch> = {}): EngagementTouch => ({
  at, side, channel: "email", kind: side === "rep" ? "email_sent" : "reply", label, detail: null, who: null, ...extra,
});  // prettier-ignore

function detail(overrides: Partial<EngagementDetail> = {}): EngagementDetail {
  const recent = Array.from({ length: 7 }, (_, index) =>
    touch(index % 2 ? "rep" : "client", index % 2 ? "Email sent" : "Email from them", `2026-10-${String(26 - index).padStart(2, "0")}T12:00:00Z`),
  );
  return {
    state: "waiting_on_us", label: "Waiting on us", reason: "They reached out 2 days ago; nobody on our side has since", since_reply: 0,
    last_rep: touch("rep", "Email sent", "2026-10-23T12:00:00Z", { who: "Rae Rep", detail: "Pricing" }),
    last_client: touch("client", "Email from them", "2026-10-26T12:00:00Z", { who: "Ana Ruiz", detail: "Re: pricing" }),
    last_touch_at: "2026-10-26T12:00:00Z",
    next_meeting: { id: "m1", title: "Kickoff", at: "2026-10-31T10:00:00Z" },
    rep_30d: 4, client_30d: 3, rep_90d: 9, client_90d: 6, meetings_90d: 2, response_rate_90d: 0.67, people_engaged_90d: 3, momentum: "up",
    topic: "Pricing",
    weeks: Array.from({ length: 12 }, (_, index) => ({ start: new Date(Date.UTC(2026, 7, 3 + index * 7)).toISOString().slice(0, 10), rep: index, client: index % 3, meetings: 0 })),
    channels: [{ channel: "email", rep: 6, client: 5 }, { channel: "call", rep: 3, client: 1 }],
    recent,
    people: [{ id: "p1", name: "Ana Ruiz", title: "VP Services", rep_touches: 3, responses: 2, last_response_at: "2026-10-26T12:00:00Z" }],
    thresholds: { engaged_days: 14, cooling_days: 45, rep_days: 14, reply_hours: 24 },
    ...overrides,
  };  // prettier-ignore
}

function show(props: Partial<Parameters<typeof EngagementPanel>[0]> = {}) {
  return render(
    <TooltipProvider>
      <MemoryRouter>
        <EngagementPanel detail={detail()} scope="deal" now={NOW} {...props} />
      </MemoryRouter>
    </TooltipProvider>,
  );
}

describe("EngagementPanel", () => {
  it("says their touches are down in plain words", () => {
    show({ detail: detail({ momentum: "down" }) });
    expect(screen.getByText("Less from them")).toBeInTheDocument();
    expect(screen.queryByText("Slowing")).not.toBeInTheDocument();
  });

  it("shows the state, why, both sides' latest touch and the next meeting", () => {
    show();
    expect(screen.getByText("Waiting on us")).toBeInTheDocument();
    expect(screen.getByText("They reached out 2 days ago; nobody on our side has since")).toBeInTheDocument();
    expect(screen.getByText("About: Pricing")).toBeInTheDocument();
    expect(screen.getByText("Picking up")).toBeInTheDocument();
    expect(screen.getByText("Re: pricing")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Next: Kickoff/ })).toHaveAttribute("href", "/meetings/m1");
    expect(screen.getByText("67%")).toBeInTheDocument();
    expect(screen.getByTestId("weekly-chart")).toBeInTheDocument();
  });

  it("lists who's engaging on a deal, and five latest touches until asked for all", async () => {
    show();
    expect(screen.getByRole("link", { name: /Ana Ruiz/ })).toHaveAttribute("href", "/prospects/p1");
    const latest = screen.getByRole("heading", { name: "Latest touches" }).parentElement!;
    expect(within(latest).getAllByRole("listitem")).toHaveLength(5);
    await userEvent.click(screen.getByRole("button", { name: "Show all 7" }));
    expect(within(latest).getAllByRole("listitem")).toHaveLength(7);
  });

  it("keeps people off a prospect's panel, and says so when nobody has touched anything", () => {
    const quiet = detail({
      state: "not_started", label: "Not started", reason: "No touches yet on either side", last_rep: null, last_client: null, next_meeting: null,
      topic: null, momentum: null, response_rate_90d: null, recent: [], channels: [], people: [],
      weeks: detail().weeks.map((week) => ({ ...week, rep: 0, client: 0 })),
    });  // prettier-ignore
    show({ detail: quiet, scope: "prospect" });
    expect(screen.getByText("Nothing from us yet")).toBeInTheDocument();
    expect(screen.getByText("Nothing from them yet")).toBeInTheDocument();
    expect(screen.getByText("No touches on either side in 12 weeks.")).toBeInTheDocument();
    expect(screen.getByText("Meetings · 90 days")).toBeInTheDocument();
    expect(screen.queryByText("Who's engaging, last 90 days")).not.toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});

describe("EngagementChip", () => {
  it("shows the state's label and nothing without engagement", () => {
    const { container, rerender } = render(<EngagementChip engagement={detail()} now={NOW} />, { wrapper: TooltipProvider });
    expect(screen.getByText("Waiting on us")).toBeInTheDocument();
    rerender(<EngagementChip engagement={null} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("engagement states", () => {
  it("lists every state once, the most pressing first, and reads the workspace's numbers", () => {
    expect(ENGAGEMENT_STATES.map((state) => state.value)).toEqual(["waiting_on_us", "engaged", "cooling", "chasing", "gone_quiet", "not_started"]);
    expect(new Set(ENGAGEMENT_STATES.map((state) => state.color)).size).toBe(ENGAGEMENT_STATES.length);
    expect(stateTone("cooling").label).toBe("Cooling");
    expect(stateRules({ engaged_days: 21, cooling_days: 60, rep_days: 10, reply_hours: 48 })[0]).toContain("48 hours");
  });
});
