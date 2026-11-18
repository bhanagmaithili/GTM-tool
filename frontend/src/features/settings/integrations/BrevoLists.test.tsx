import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BrevoLists } from "./BrevoLists";

const state = vi.hoisted(() => ({
  data: undefined as unknown,
  refetch: vi.fn(),
}));
vi.mock("@/shared/api/generated/marketing-tool-connections/marketing-tool-connections", () => ({
  useBrevoListsAndSenders: () => ({ data: state.data, isError: false, isFetching: false, refetch: state.refetch }),
}));

describe("BrevoLists", () => {
  it("reads nothing until the button is pressed, then shows ids, names, sizes and senders", () => {
    render(<BrevoLists />);
    expect(state.refetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Show lists and senders" }));
    expect(state.refetch).toHaveBeenCalledTimes(1);
  });

  it("shows the pairs and each sender with its state", () => {
    state.data = { ok: true, message: null, lists: [{ id: 3, name: "Newsletter", size: 812 }], senders: [{ id: 1, name: "Beacon", email: "hello@beacon.li", active: true }, { id: 2, name: "Old", email: "old@beacon.li", active: false }] };
    render(<BrevoLists />);
    expect(screen.getByText(/3: Newsletter \(812 contacts\)/)).toBeInTheDocument();
    expect(screen.getByText(/Beacon <hello@beacon.li>, active/)).toBeInTheDocument();
    expect(screen.getByText(/Old <old@beacon.li>, not active/)).toBeInTheDocument();
  });

  it("says why when Brevo could not be read", () => {
    state.data = { ok: false, message: "Brevo refused the key.", lists: [], senders: [] };
    render(<BrevoLists />);
    expect(screen.getByText("Brevo refused the key.")).toBeInTheDocument();
  });
});
