import { act, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useFindSetting } from "./useFindSetting";

const toasts = vi.hoisted(() => ({ info: vi.fn() }));
vi.mock("@/shared/ui", () => ({ toast: toasts }));

function Page({ withSetting }: { withSetting: boolean }) {
  useFindSetting();
  const location = useLocation();
  return (
    <div>
      <span data-testid="where">{location.pathname + location.search}</span>
      {withSetting ? <div data-setting="warm-up">Warm-up</div> : null}
    </div>
  );
}

function FindOnly({ children }: { children: ReactNode }) {
  useFindSetting();
  return <div>{children}</div>;
}

function show(withSetting: boolean, at = "/settings/inboxes?find=warm-up") {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <Routes>
        <Route
          path="/settings/:section"
          element={<Page withSetting={withSetting} />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("opening a setting from a search", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Element.prototype.scrollIntoView = vi.fn();
    toasts.info.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("scrolls to it, rings it until the person acts, and takes only ?find out of the address", () => {
    show(true, "/settings/fields?field=account.status&find=warm-up");
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
    const found = screen.getByText("Warm-up");
    expect(found).toHaveClass("setting-found");
    const where = screen.getByTestId("where").textContent;
    expect(where).toContain("field=account.status");
    expect(where).not.toContain("find=");
    // still ringed well after the old two seconds, and a keypress right away (the page settling) does not end it
    act(() => vi.advanceTimersByTime(8000));
    expect(found).toHaveClass("setting-found");
    act(() => {
      window.dispatchEvent(new Event("keydown"));
    });
    expect(found).not.toHaveClass("setting-found");
  });

  it("ends the ring after a while even if the person does nothing", () => {
    show(true);
    const found = screen.getByText("Warm-up");
    act(() => vi.advanceTimersByTime(15_100));
    expect(found).not.toHaveClass("setting-found");
  });

  it("tells two settings with one name apart by the card named in ?in=", () => {
    render(
      <MemoryRouter initialEntries={["/settings/alerts?find=days&in=second"]}>
        <Routes>
          <Route
            path="/settings/:section"
            element={
              <FindOnly>
                <div data-setting="first"><span data-setting="days">one</span></div>
                <div data-setting="second"><span data-setting="days">two</span></div>
              </FindOnly>
            }
          />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("two")).toHaveClass("setting-found");
    expect(screen.getByText("one")).not.toHaveClass("setting-found");
  });

  it("says so when the exact setting never appears, and still leaves the section open", () => {
    show(false);
    act(() => vi.advanceTimersByTime(8100));
    expect(toasts.info).toHaveBeenCalledWith(
      expect.stringContaining("couldn't find that exact setting"),
    );
    expect(screen.getByTestId("where").textContent).toBe("/settings/inboxes");
  });
});
