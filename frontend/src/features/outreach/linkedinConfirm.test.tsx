import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftCard, ReviewPage } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { LinkedInProgressLine } from "./LinkedInProgressLine";
import { anyWaiting, hintDue, reviewPollInterval } from "./linkedinProgress";
import { OpenLink } from "./OpenLink";
import { useJustConfirmed } from "./useJustConfirmed";

const api = vi.hoisted(() => ({ opened: vi.fn(), toast: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ outreachDraftLinkedinOpened: api.opened }));
vi.mock("@/shared/ui", async (load) => ({ ...(await load<object>()), toast: Object.assign(vi.fn(), { success: api.toast, error: vi.fn() }) }));

const NOW = new Date("2026-11-05T18:00:00Z");
const card = (fields: object = {}): DraftCard =>
  ({ id: "d1", channel: "linkedin_message", channel_label: "LinkedIn message", contact: { id: "c1", name: "Dana Lee", linkedin_url: "https://www.linkedin.com/in/dana" }, ...fields }) as unknown as DraftCard;

describe("LinkedIn progress", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("says Waiting for Watchtower to confirm from the click, and Watchtower confirmed with the time once Watchtower sees it", () => {
    const { rerender } = render(<LinkedInProgressLine item={card({ linkedin_state: "waiting_for_linkedin", linkedin_clicked_at: "2026-11-05T17:59:00Z" })} now={NOW} />);
    expect(screen.getByRole("status")).toHaveTextContent(/Waiting for Watchtower to confirm/);
    expect(screen.getByRole("status")).toHaveTextContent(/opened/);
    rerender(<LinkedInProgressLine item={card({ linkedin_state: "confirmed", linkedin_confirmed_at: "2026-11-05T18:00:00Z" })} now={NOW} />);
    expect(screen.getByRole("status")).toHaveTextContent(/Watchtower confirmed · /);
  });

  it("says nothing for a step that hasn't been opened", () => {
    const { container } = render(<LinkedInProgressLine item={card()} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("hints after a few minutes when Watchtower is running, and says to press Mark sent at once when it isn't", () => {
    const waiting = (fields: object) => card({ linkedin_state: "waiting_for_linkedin", linkedin_clicked_at: "2026-11-05T17:55:00Z", ...fields });
    const { unmount } = render(<LinkedInProgressLine item={waiting({ linkedin_running: true })} now={NOW} />);
    expect(screen.getByText("Open the profile on LinkedIn (Watchtower watches the page), or press Mark sent.")).toBeInTheDocument();
    unmount();
    const { unmount: second } = render(<LinkedInProgressLine item={waiting({ linkedin_running: false, linkedin_clicked_at: "2026-11-05T17:59:50Z" })} now={NOW} />);
    expect(screen.getByText("Watchtower isn't running: press Mark sent.")).toBeInTheDocument();
    expect(screen.queryByText(/Watchtower watches the page/)).toBeNull();
    second();
    render(<LinkedInProgressLine item={waiting({ linkedin_running: true, linkedin_clicked_at: "2026-11-05T17:59:00Z" })} now={NOW} />);
    expect(screen.queryByText(/Watchtower watches the page/)).toBeNull();
  });

  it("only hints once three minutes have passed, and only for a waiting step", () => {
    expect(hintDue(card({ linkedin_state: "waiting_for_linkedin", linkedin_clicked_at: "2026-11-05T17:58:30Z" }), NOW)).toBe(false);
    expect(hintDue(card({ linkedin_state: "waiting_for_linkedin", linkedin_clicked_at: "2026-11-05T17:56:00Z" }), NOW)).toBe(true);
    expect(hintDue(card({ linkedin_state: "confirmed", linkedin_clicked_at: "2026-11-05T17:00:00Z" }), NOW)).toBe(false);
    expect(anyWaiting([card(), card({ linkedin_state: "waiting_for_linkedin" })])).toBe(true);
    expect(anyWaiting([card({ linkedin_state: "confirmed" })])).toBe(false);
  });
});

describe("Review & send polling", () => {
  it("polls every few seconds only while a LinkedIn step waits, on any list, and at the usual pace otherwise", () => {
    const waiting = card({ linkedin_state: "waiting_for_linkedin" });
    const page = (fields: object) => ({ approved: [], due_today: [], overdue: [], ...fields }) as unknown as ReviewPage;
    expect(reviewPollInterval(page({ waiting_for_watchtower: [waiting] }))).toBe(3000);
    expect(reviewPollInterval(page({ approved: [waiting] }))).toBe(3000);
    expect(reviewPollInterval(page({ waiting_for_watchtower: [card({ linkedin_state: "confirmed" })] }))).toBe(20_000);
    expect(reviewPollInterval(undefined)).toBe(20_000);
  });
});

describe("Open link", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.opened.mockResolvedValue(undefined);
  });

  function open(found: DraftCard, onOpened = vi.fn()) {
    const tab = { opener: {} };
    const opener = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    render(
      <MemoryRouter>
        <TooltipProvider>
          <OpenLink card={found} words="Hi Dana" onOpened={onOpened} />
        </TooltipProvider>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: /Open link/ }));
    return { opener, onOpened };
  }

  it("opens the conversation when it's known, and tells the CRM so the card says Waiting for Watchtower to confirm", async () => {
    const { opener, onOpened } = open(card({ contact: { id: "c1", name: "Dana Lee", linkedin_url: "https://www.linkedin.com/in/dana", thread_url: "https://www.linkedin.com/messaging/thread/2-abc/" } }));
    expect(opener).toHaveBeenCalledWith("https://www.linkedin.com/messaging/thread/2-abc/", "_blank");
    await waitFor(() => expect(api.opened).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(onOpened).toHaveBeenCalled());
  });

  it("opens their profile when there's no thread", () => {
    const { opener } = open(card());
    expect(opener).toHaveBeenCalledWith("https://www.linkedin.com/in/dana", "_blank");
  });
});

describe("Just confirmed", () => {
  it("keeps a step that was waiting and has left the queue, as Confirmed, with a toast", async () => {
    const waiting = card({ linkedin_state: "waiting_for_linkedin" });
    const { result, rerender } = renderHook(({ cards }) => useJustConfirmed(cards), { initialProps: { cards: [waiting] } });
    expect(result.current).toEqual([]);
    await act(async () => rerender({ cards: [] }));
    expect(result.current).toHaveLength(1);
    expect(result.current[0]).toMatchObject({ id: "d1", linkedin_state: "confirmed" });
    expect(api.toast).toHaveBeenCalledWith("Confirmed ✓ Dana Lee", expect.anything());
  });

  it("also catches the same card turning confirmed while it's still listed", async () => {
    const { result, rerender } = renderHook(({ cards }) => useJustConfirmed(cards), { initialProps: { cards: [card({ linkedin_state: "waiting_for_linkedin" })] } });
    await act(async () => rerender({ cards: [card({ linkedin_state: "confirmed", linkedin_confirmed_at: "2026-11-05T18:00:00Z" })] }));
    expect(result.current).toHaveLength(1);
  });
});
