import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { page } from "./chunkRecovery";
import ErrorBoundary from "./ErrorBoundary";

let shouldThrow = true;

function Flaky({ label }: { label: string }) {
  if (shouldThrow) throw new Error("widget crashed");
  return <div>{label}</div>;
}

beforeEach(() => {
  shouldThrow = true;
  // React logs caught render errors; keep the test output readable.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("keeps the shell around a crashed route and recovers when the path changes", () => {
  const { rerender } = render(
    <div>
      <nav>Shell nav</nav>
      <ErrorBoundary variant="route" resetKey="/pipeline">
        <Flaky label="Pipeline page" />
      </ErrorBoundary>
    </div>,
  );

  expect(screen.getByText("Shell nav")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent("This page hit an error");

  shouldThrow = false;
  rerender(
    <div>
      <nav>Shell nav</nav>
      <ErrorBoundary variant="route" resetKey="/tasks">
        <Flaky label="Tasks page" />
      </ErrorBoundary>
    </div>,
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText("Tasks page")).toBeInTheDocument();
});

it("lets the user retry a crashed route in place", () => {
  render(
    <ErrorBoundary variant="route" resetKey="/pipeline">
      <Flaky label="Pipeline page" />
    </ErrorBoundary>,
  );
  shouldThrow = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(screen.getByText("Pipeline page")).toBeInTheDocument();
});

it("still shows the full-screen fallback at the app level", () => {
  render(
    <ErrorBoundary>
      <Flaky label="App" />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
});

function StalePage(): never {
  throw new TypeError("Failed to fetch dynamically imported module: https://crm/assets/MeetingsPage-old.js");
}

it("shows an update, not an error, when a deploy replaced the page's file, and reloads into the new version", () => {
  window.sessionStorage.clear();
  const reload = vi.spyOn(page, "reload").mockImplementation(() => {});
  render(
    <ErrorBoundary variant="route" resetKey="/meetings">
      <StalePage />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("status")).toHaveTextContent("Updating to the latest version");
  expect(screen.queryByText("This page hit an error")).not.toBeInTheDocument();
  expect(reload).toHaveBeenCalledTimes(1);
});

it("shows the error with its Reload button when the file is still missing after a reload", () => {
  window.sessionStorage.setItem("beacon:stale-chunk-reload", String(Date.now() - 20_000));
  const reload = vi.spyOn(page, "reload").mockImplementation(() => {});
  render(
    <ErrorBoundary variant="route" resetKey="/meetings">
      <StalePage />
    </ErrorBoundary>,
  );
  expect(screen.getByText("This page hit an error")).toBeInTheDocument();
  expect(reload).not.toHaveBeenCalled();
});

function NoDefaultPage(): never {
  throw new TypeError("Cannot read properties of undefined (reading 'default')");
}

it("treats a lazy page with no default export (its old chunk is gone) as an update, reloads once, and does not loop", () => {
  window.sessionStorage.clear();
  const reload = vi.spyOn(page, "reload").mockImplementation(() => {});
  const view = render(
    <ErrorBoundary variant="route" resetKey="/a">
      <NoDefaultPage />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("status")).toHaveTextContent("Updating to the latest version");
  expect(reload).toHaveBeenCalledTimes(1);
  view.unmount();
  render(
    <ErrorBoundary variant="route" resetKey="/a">
      <NoDefaultPage />
    </ErrorBoundary>,
  );
  expect(reload).toHaveBeenCalledTimes(1); // the second failure inside the minute shows the error instead of reloading again
});
