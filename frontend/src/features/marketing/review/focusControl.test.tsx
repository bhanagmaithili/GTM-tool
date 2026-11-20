import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useFocusControl } from "./focusControl";

const toast = vi.hoisted(() => ({ info: vi.fn() }));
vi.mock("@/shared/ui", () => ({ toast }));

function Probe({ focus, present }: { focus: string | null; present: boolean }) {
  useFocusControl(focus);
  return present ? <div data-focus="approve"><button type="button">Approve</button></div> : <div />;
}

describe("Take action focus", () => {
  afterEach(() => vi.useRealTimers());

  it("scrolls to the named control, highlights it and moves focus into it", () => {
    vi.useFakeTimers();
    Element.prototype.scrollIntoView = vi.fn();
    const view = render(<Probe focus="approve" present />);
    vi.advanceTimersByTime(200);
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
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
