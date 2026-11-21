import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useFocusControl } from "./focusControl";

const toast = vi.hoisted(() => ({ info: vi.fn() }));
vi.mock("@/shared/ui", () => ({ toast }));

function Probe({ focus, present }: { focus: string | null; present: boolean }) {
  useFocusControl(focus);
  return <div ref={(el) => { if (el) el.style.overflowY = "auto"; }}>{present ? <div data-focus="approve"><button type="button">Approve</button></div> : <div />}</div>;
}

describe("Take action focus", () => {
  afterEach(() => vi.useRealTimers());

  it("keeps the drawer at the top, highlights the named control and moves focus into it", () => {
    vi.useFakeTimers();
    Element.prototype.scrollIntoView = vi.fn();
    const scrollTo = vi.fn();
    Element.prototype.scrollTo = scrollTo;
    const view = render(<Probe focus="approve" present />);
    vi.advanceTimersByTime(200);
    expect(scrollTo).toHaveBeenCalledWith({ top: 0 });
    expect(Element.prototype.scrollIntoView).not.toHaveBeenCalled(); // never scrolled into the middle
    expect(view.container.querySelector("[data-focus]")).toHaveClass("ring-2");
    expect(document.activeElement).toBe(view.getByRole("button", { name: "Approve" }));
    vi.advanceTimersByTime(3000);
    expect(view.container.querySelector("[data-focus]")).not.toHaveClass("ring-2");
  });

  it("says this was already done when the control is not there, and does nothing without a focus", () => {
    vi.useFakeTimers();
    render(<Probe focus="approve" present={false} />);
    vi.advanceTimersByTime(200);
    expect(toast.info).toHaveBeenCalledWith("This was already done");
    toast.info.mockClear();
    render(<Probe focus={null} present={false} />);
    vi.advanceTimersByTime(200);
    expect(toast.info).not.toHaveBeenCalled();
  });
});
