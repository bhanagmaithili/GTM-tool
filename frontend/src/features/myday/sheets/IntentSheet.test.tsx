import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AlertView } from "@/shared/api/generated/model";
import { IntentSheet } from "./IntentSheet";

const actions = vi.hoisted(() => ({ resolve: vi.fn(), snooze: vi.fn(), onDone: (() => {}) as () => void }));

vi.mock("@/features/intent/HighIntent", () => ({ AlertDetails: ({ alert }: { alert: AlertView }) => <p>{alert.why_now}</p> }));
vi.mock("@/features/intent/useAlertActions", () => ({
  useAlertActions: (onDone: () => void) => ({
    busy: false,
    resolve: (id: string) => {
      actions.resolve(id);
      onDone();
    },
    snooze: actions.snooze,
  }),
}));

const alert = (id: string, over: Partial<AlertView> = {}): AlertView =>
  ({ id, kind: "buying_signal", title: `Signal ${id}`, deal_id: `d${id}`, deal_name: `Deal ${id}`, why_now: `Because ${id}`, silent: true, evidence: [], contacts: [], ...over }) as unknown as AlertView;

const show = (alerts: AlertView[], canAct = true, onClose = () => {}) =>
  render(
    <MemoryRouter>
      <IntentSheet alerts={alerts} canAct={canAct} onClose={onClose} />
    </MemoryRouter>,
  );

describe("the intent sheet", () => {
  beforeEach(() => {
    actions.resolve.mockReset();
    actions.snooze.mockReset();
  });

  it("explains that nobody was emailed about a silent alert", () => {
    show([alert("1")]);
    expect(screen.getByText(/Nobody was emailed about this: intent alerts are in silent mode/)).toBeInTheDocument();
    expect(screen.getByText("Because 1")).toBeInTheDocument();
  });

  it("says nothing about silent mode once it's off", () => {
    show([alert("1", { silent: false })]);
    expect(screen.queryByText(/Nobody was emailed/)).toBeNull();
  });

  it("resolves and snoozes, and links to the deal", () => {
    show([alert("1")]);
    fireEvent.click(screen.getByRole("button", { name: "Snooze 1 week" }));
    expect(actions.snooze).toHaveBeenCalledWith("1");
    expect(screen.getByRole("link", { name: "Open deal" })).toHaveAttribute("href", "/deals/d1?tab=cycle");
  });

  it("closes after resolving the only alert", () => {
    const onClose = vi.fn();
    show([alert("1")], true, onClose);
    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("works through a group one at a time, and says when it's finished", () => {
    show([alert("1"), alert("2")]);
    expect(screen.getByRole("heading", { name: "2 buying signals" })).toBeInTheDocument();
    expect(screen.getByText(/Nobody was emailed about these/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Resolve" })[0]);
    expect(screen.getByRole("heading", { name: "1 buying signals" })).toBeInTheDocument();
    expect(screen.queryByText("Because 1")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
    expect(screen.getByText("All dealt with.")).toBeInTheDocument();
  });

  it("offers a teammate's day the reading, not the actions", () => {
    show([alert("1")], false);
    expect(screen.queryByRole("button", { name: "Resolve" })).toBeNull();
    expect(screen.getByRole("link", { name: "Open deal" })).toBeInTheDocument();
  });
});
