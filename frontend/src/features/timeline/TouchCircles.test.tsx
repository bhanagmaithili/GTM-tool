import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { PersonTouches, TouchOut } from "@/shared/api/generated/model";
import { formatDate } from "@/shared/lib/format";
import { TooltipProvider } from "@/shared/ui";
import { summaryLine } from "./summaryLine";
import { TouchRow } from "./TouchCircles";

const show = (element: ReactElement) => render(element, { wrapper: ({ children }) => <MemoryRouter><TooltipProvider>{children}</TooltipProvider></MemoryRouter> });
const touch = (number: number, patch: Partial<TouchOut> = {}): TouchOut => ({ number, channel: "email", state: "sent", at: "2026-10-12T09:00:00Z", step_name: null, by: null, first_line: null, reply_label: null, reply_summary: null, activity_id: null, ...patch });
const row = (touches: TouchOut[], patch: Partial<PersonTouches> = {}): PersonTouches => ({ prospect_id: "p1", name: "Jordan Vale", title: null, touches, earlier: 0, current: null, pace: { state: "none", late_days: null, step: null, act: null }, ...patch });

describe("TouchRow", () => {
  it("says who hasn't been contacted", () => {
    show(<TouchRow row={row([])} />);
    expect(screen.getByText("Not contacted")).toBeInTheDocument();
  });

  it("gives each touch a circle that says what happened, in order", () => {
    show(<TouchRow row={row([touch(1), touch(2, { channel: "call", state: "positive", reply_label: "Interested" }), touch(3, { channel: "linkedin", state: "planned", at: null })])} />);

    const day = formatDate("2026-10-12T09:00:00Z");
    const circles = screen.getAllByRole("link");
    expect(circles.map((circle) => circle.getAttribute("aria-label"))).toEqual([`Touch 1, Email, No response yet, ${day}`, `Touch 2, Call, Interested, ${day}`, "Touch 3, LinkedIn, Not sent yet"]);
    expect(circles[1].className).toContain("bg-tag-green-bg");
    expect(circles[2].className).toContain("border-dashed");
  });

  it("opens the person's activity, or their outreach for what's still to come", () => {
    show(<TouchRow row={row([touch(1), touch(2, { state: "planned" })])} />);

    const [sent, planned] = screen.getAllByRole("link");
    expect(sent).toHaveAttribute("href", "/prospects/p1?tab=activity");
    expect(planned).toHaveAttribute("href", "/prospects/p1?tab=outreach");
  });

  it("keeps a long history to one line, counting what came before", () => {
    const many = Array.from({ length: 20 }, (_, index) => touch(index + 6));
    show(<TouchRow row={row(many, { earlier: 5 })} />);

    expect(screen.getAllByRole("link")).toHaveLength(12);
    expect(screen.getByText("+13")).toBeInTheDocument();
    expect(screen.getAllByRole("link")[11].getAttribute("aria-label")).toContain("Touch 25");
  });

  it("says where the campaign stands and what's next", () => {
    show(<TouchRow row={row([touch(1)], { current: { label: "Step 2 of 10", step: 2, of: 10, next_label: "Call", next_at: "2026-10-14T09:00:00Z" } })} />);

    expect(screen.getByText(`Step 2 of 10 · next: Call, ${formatDate("2026-10-14T09:00:00Z")}`)).toBeInTheDocument();
  });
});

describe("summaryLine", () => {
  const base = { people: 6, reached: 6, positive: 0, negative: 0, no_reply: 6, positive_touches: [] };

  it("reads like the spec's example", () => {
    expect(summaryLine({ people: 6, reached: 6, positive: 2, negative: 1, no_reply: 3, positive_touches: [3, 4] })).toBe("6 people, 6 reached, 2 positive (touches 3 and 4), 1 not interested, 3 no reply yet");
  });

  it("leaves out what's zero, and handles one", () => {
    expect(summaryLine(base)).toBe("6 people, 6 reached, 6 no reply yet");
    expect(summaryLine({ ...base, people: 1, reached: 1, positive: 1, no_reply: 0, positive_touches: [2] })).toBe("1 person, 1 reached, 1 positive (touch 2)");
  });
});
