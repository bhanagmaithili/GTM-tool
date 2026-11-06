import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DraftDetail } from "@/shared/api/generated/model";
import { FaqUsed } from "./FaqUsed";

const api = vi.hoisted(() => ({ suggest: vi.fn() }));
vi.mock("@/shared/api/generated/faqs/faqs", () => ({ suggestQuestion: api.suggest }));

const detail = (inputs: Record<string, unknown> | null): DraftDetail => ({ card: {} as never, signals: [], touches: [], inputs });

describe("FAQ on the draft card", () => {
  it("shows nothing unless the agent reported something", () => {
    const { container } = render(<FaqUsed detail={detail({ signal_ids: [] })} />);
    expect(container.textContent).toBe("");
  });

  it("names the FAQ used", () => {
    render(<FaqUsed detail={detail({ faq_used: [{ id: "f1", question: "Does Beacon support single sign on?" }] })} />);
    expect(screen.getByText("FAQ used")).toBeTruthy();
    expect(screen.getByText("Does Beacon support single sign on?")).toBeTruthy();
  });

  it("flags a question no FAQ covered and lets the rep send it to Suggestions", async () => {
    api.suggest.mockResolvedValue(undefined);
    render(<FaqUsed detail={detail({ faq_gap: ["Does it work offline?"] })} />);
    expect(screen.getByText(/No approved FAQ covers this/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send to Suggestions" }));
    await waitFor(() => expect(api.suggest).toHaveBeenCalledWith({ question: "Does it work offline?" }));
    await waitFor(() => expect((screen.getByRole("button", { name: "Sent" }) as HTMLButtonElement).disabled).toBe(true));
  });
});
