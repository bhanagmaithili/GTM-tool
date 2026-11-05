import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SendBackAll } from "./SendBackAll";

const api = vi.hoisted(() => ({ send: vi.fn(), invalidate: vi.fn(async () => undefined), ok: vi.fn(), fail: vi.fn() }));

vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: api.invalidate }) }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ sendOutreachBackToReview: api.send, getGetReviewPageQueryKey: () => ["review"], getGetReviewCountQueryKey: () => ["count"] }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: { success: api.ok, error: api.fail } }));

describe("Send all back to review", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => "mockClear" in fn && fn.mockClear());
    api.send.mockResolvedValue({ returned: 3, skipped: 1 });
  });

  it("says what it does first, sends nothing until confirmed, then refreshes the page and says how many came back", async () => {
    render(<SendBackAll count={4} />);
    fireEvent.click(screen.getByRole("button", { name: "Send all back to review (4)" }));
    expect(screen.getByText(/Nothing is sent or logged/)).toBeTruthy();
    expect(api.send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Send back to review" }));
    await waitFor(() => expect(api.send).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.ok).toHaveBeenCalledWith("3 steps are back on Review & send", expect.objectContaining({ description: expect.stringContaining("1 was left") })));
    expect(api.invalidate).toHaveBeenCalledTimes(2);
  });

  it("Cancel closes it without sending anything", () => {
    render(<SendBackAll count={2} />);
    fireEvent.click(screen.getByRole("button", { name: /Send all back to review/ }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(api.send).not.toHaveBeenCalled();
  });
});
