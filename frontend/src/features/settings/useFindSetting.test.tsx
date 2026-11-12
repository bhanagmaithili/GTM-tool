import { act, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useFindSetting } from "./useFindSetting";

const toasts = vi.hoisted(() => ({ info: vi.fn() }));
vi.mock("@/shared/ui", () => ({ toast: toasts }));

function Page({ withSetting }: { withSetting: boolean }) {
  useFindSetting("inboxes");
  const location = useLocation();
  return (
    <div>
      <span data-testid="where">{location.pathname + location.search}</span>
      {withSetting ? <div data-setting="warm-up">Warm-up</div> : null}
    </div>
  );
}

function FindOnly({ children }: { children: ReactNode }) {
  useFindSetting("alerts");
  return <div>{children}</div>;
}

function show(withSetting: boolean) {
  return render(
    <MemoryRouter initialEntries={["/settings/inboxes?find=warm-up"]}>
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

  it("scrolls to it, highlights it for a moment, and takes ?find out of the address", () => {
    show(true);
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
    const found = screen.getByText("Warm-up");
    expect(found).toHaveClass("setting-found");
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/inboxes");
    expect(screen.getByTestId("where").textContent).not.toContain("find=");
    act(() => vi.advanceTimersByTime(3000));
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
    act(() => vi.advanceTimersByTime(4100));
    expect(toasts.info).toHaveBeenCalledWith(
      expect.stringContaining("couldn't find that exact setting"),
    );
    expect(screen.getByTestId("where").textContent).toBe("/settings/inboxes");
  });
});
