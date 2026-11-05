import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { ConfirmCallRun } from "./ConfirmCallRun";

const people = (count: number, accounts: number) =>
  Array.from({ length: count }, (_, index) => ({ id: `p${index}`, name: `Person ${index}`, account: { id: `a${index % accounts}`, name: `Account ${index % accounts}` } }) as unknown as ProspectListItem);

describe("ConfirmCallRun", () => {
  it("asks with the count and the accounts, and starts on a yes", () => {
    const start = vi.fn();
    render(<ConfirmCallRun run={{ rows: people(214, 6), total: 214 }} onCancel={vi.fn()} onStart={start} />);
    expect(screen.getByText("Call 214 people at 6 accounts?")).toBeInTheDocument();
    expect(screen.queryByText(/calls the first/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start calling" }));
    expect(start).toHaveBeenCalled();
  });

  it("says so when the list is bigger than one run takes", () => {
    render(<ConfirmCallRun run={{ rows: people(300, 9), total: 412 }} onCancel={vi.fn()} onStart={vi.fn()} />);
    expect(screen.getByText("Call 300 people at 9 accounts?")).toBeInTheDocument();
    expect(screen.getByText(/412 can be called. A run takes 300, so this calls the first 300/)).toBeInTheDocument();
  });

  it("doesn't start on cancel", () => {
    const start = vi.fn();
    const cancel = vi.fn();
    render(<ConfirmCallRun run={{ rows: people(60, 2), total: 60 }} onCancel={cancel} onStart={start} />);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(cancel).toHaveBeenCalled();
    expect(start).not.toHaveBeenCalled();
  });
});
