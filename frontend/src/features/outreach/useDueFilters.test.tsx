import { fireEvent, render, renderHook, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { useDueFilters } from "./useDueFilters";

const card = (id: string, channel: string, label: string, zone: string | null, phone: string | null = "+15550100", phone_status = "unknown"): DraftCard =>
  ({ id, channel, channel_label: label, contact: { id: `c-${id}`, name: id, timezone: zone, phone, phone_status } }) as unknown as DraftCard;

const due = [
  card("dana", "call_task", "Call", "America/New_York"),
  card("raj", "call_task", "Call", "Asia/Kolkata"),
  card("nonum", "call_task", "Call", "Asia/Kolkata", null),
  card("eve", "linkedin_connect", "LinkedIn connect", "America/New_York"),
  card("zed", "email", "Email", null),
];

/** Draw the filters as they are now and tick an option in one of them, like a rep would. */
function pick(controls: React.ReactNode, filter: string, option: string) {
  const { unmount } = render(<>{controls}</>);
  fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${filter}`) }));
  fireEvent.click(screen.getByRole("menuitemcheckbox", { name: new RegExp(`^${option}`) }));
  unmount();
}

describe("Due today filters", () => {
  it("shows everything, and the calls with a number to dial, until a filter is chosen", () => {
    const { result } = renderHook(() => useDueFilters(due));
    expect(result.current.shown.map((c) => c.id)).toEqual(["dana", "raj", "nonum", "eve", "zed"]);
    expect(result.current.calls.map((c) => c.id)).toEqual(["dana", "raj"]);
  });

  it("leaves a number a rep already marked wrong out of Start calling, and keeps its card in the list", () => {
    const { result } = renderHook(() => useDueFilters([...due, card("wrong", "call_task", "Call", "Asia/Kolkata", "+15550199", "invalid")]));
    expect(result.current.shown.map((c) => c.id)).toContain("wrong");
    expect(result.current.calls.map((c) => c.id)).toEqual(["dana", "raj"]);
  });

  it("offers only what's in the list, with how many each has", () => {
    const { result } = renderHook(() => useDueFilters(due));
    render(<>{result.current.controls}</>);
    fireEvent.click(screen.getByRole("button", { name: /^Activity/ }));
    expect(screen.getAllByRole("menuitemcheckbox").map((o) => o.textContent)).toEqual(["Call (3)", "Email (1)", "LinkedIn connect (1)"]);
  });

  it("counts the time zones from what the chosen activities leave, and keeps a chosen zone on offer", () => {
    const { result, rerender } = renderHook(() => useDueFilters(due));
    const zones = () => {
      const { unmount } = render(<>{result.current.controls}</>);
      fireEvent.click(screen.getByRole("button", { name: /^Time zone/ }));
      const listed = screen.getAllByRole("menuitemcheckbox").map((o) => o.textContent);
      unmount();
      return listed;
    };
    expect(zones()).toEqual(["India (2)", "US Eastern (2)", "Time zone unknown (1)"]);

    pick(result.current.controls, "Activity", "Email");
    rerender();
    expect(zones()).toEqual(["Time zone unknown (1)"]);

    pick(result.current.controls, "Time zone", "Time zone unknown");
    pick(result.current.controls, "Activity", "Email"); // Email off again, Call on
    rerender();
    pick(result.current.controls, "Activity", "Call");
    rerender();
    expect(zones()).toEqual(["India (2)", "US Eastern (1)", "Time zone unknown (0)"]);
  });

  it("takes several choices in each filter, and both together", () => {
    const { result, rerender } = renderHook(() => useDueFilters(due));
    pick(result.current.controls, "Activity", "Call");
    rerender();
    pick(result.current.controls, "Activity", "Email");
    rerender();
    expect(result.current.shown.map((c) => c.id)).toEqual(["dana", "raj", "nonum", "zed"]);

    pick(result.current.controls, "Time zone", "India");
    rerender();
    pick(result.current.controls, "Time zone", "Time zone unknown");
    rerender();
    expect(result.current.shown.map((c) => c.id)).toEqual(["raj", "nonum", "zed"]);
    expect(result.current.calls.map((c) => c.id)).toEqual(["raj"]);
  });
});
