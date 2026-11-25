import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { TrainingSection } from "@/features/settings/admin/TrainingSection";
import TrainingLibraryPage from "./TrainingLibraryPage";
import { PageHelp, TrainingBanner, WhatsNew } from "./TrainingPrompts";

const api = vi.hoisted(() => ({ paused: false, watchtower: undefined as unknown, home: null as unknown, report: null as unknown, run: vi.fn(), later: vi.fn(() => Promise.resolve()) }));

vi.mock("@/shared/api/generated/linkedin-send/linkedin-send", () => ({ useGetMyLinkedinSend: () => ({ data: api.watchtower }) }));
vi.mock("@tanstack/react-query", async (load) => ({ ...(await load<object>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));
vi.mock("./pause", () => ({ get RELEASE_NOTES_PAUSED() { return api.paused; } }));
vi.mock("./TrainingProvider", () => ({ useTraining: () => ({ active: false, starting: false, run: api.run }) }));
vi.mock("@/shared/api/generated/training/training", () => ({
  useGetTraining: () => ({ data: api.home, isLoading: false, error: null }),
  useGetTrainingReport: () => ({ data: api.report, isLoading: false, error: null }),
  getGetTrainingQueryKey: () => ["training"],
  laterForRelease: api.later,
}));

// A small fixed library, so these tests don't render every simulation (it grows each release and made the file slow under load).
vi.mock("./catalog", async (load) => {
  const sim = (id: string, title: string, personas: string[], routes: string[]) => ({
    id, title, personas, feature: "f", spec_sections: [], release: "v2.4", version: "v2.4", duration_min: 2, sandbox: "s", routes, summary: `${title} summary`, learned: ["One thing"],
    steps: [1, 2, 3, 4].map((n) => ({ id: `s${n}`, text: `Step ${n}`, action: "next" })),
  });  // prettier-ignore
  return {
    ...(await load<object>()),
    SIMULATIONS: [
      sim("rep-campaign-pause", "Pause a campaign by hand", ["ae", "sdr"], ["/campaigns"]),
      sim("rep-review-send", "Review and send today's drafts", ["ae", "sdr"], ["/review-send"]),
      sim("annie-sourcing-review", "Review today's sourced accounts", ["annie"], ["/sourcing"]),
    ],
    EARLIER_VERSIONS: [],
  };
});

const RELEASE = { id: "r1", version: "v2.4", title: "Go-live", released_at: "2026-11-01T00:00:00Z", required: true, required_by: "2026-11-02", notes: { ae: "Your drafts are on Review & send." }, mine: ["rep-campaign-pause", "rep-review-send"] };
const HOME = { personas: ["ae"], statuses: [{ simulation_id: "rep-campaign-pause", status: "completed", completed_at: "2026-11-01T00:00:00Z" }], releases: [RELEASE], whats_new: [RELEASE], required: ["rep-review-send"] };

const show = (node: React.ReactNode) =>
  render(
    <MemoryRouter initialEntries={["/review-send"]}>
      <TooltipProvider>{node}</TooltipProvider>
    </MemoryRouter>,
  );

beforeEach(() => {
  api.home = HOME;
  api.run.mockReset();
  api.later.mockClear();
  window.sessionStorage.clear();
});

describe("the training library", () => {
  it("starts a simulation either way, and filters by who it's for", () => {
    show(<TrainingLibraryPage />);
    const row = screen.getByText("Pause a campaign by hand").closest("li") as HTMLElement;
    expect(within(row).getByText(/Completed/)).toBeInTheDocument();
    fireEvent.click(within(row).getByRole("button", { name: "Show me" }));
    expect(api.run).toHaveBeenCalledWith("rep-campaign-pause", "show_me");
    fireEvent.click(within(row).getByRole("button", { name: "Let me try" }));
    expect(api.run).toHaveBeenCalledWith("rep-campaign-pause", "let_me_try");
    fireEvent.change(screen.getByLabelText("Who it's for"), { target: { value: "annie" } });
    expect(screen.queryByText("Pause a campaign by hand")).not.toBeInTheDocument();
    expect(screen.getByText("Review today's sourced accounts")).toBeInTheDocument();
  });

  it("writes out a simulation's steps for anyone who'd rather read", () => {
    show(<TrainingLibraryPage />);
    const row = screen.getByText("Pause a campaign by hand").closest("li") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Read" }));
    expect(screen.getByRole("dialog").querySelectorAll("ol li").length).toBeGreaterThan(3);
  });

  it("lists releases with what changed for this person", () => {
    show(<TrainingLibraryPage />);
    expect(within(screen.getByRole("region", { name: "Releases" })).getByText("Your drafts are on Review & send.")).toBeInTheDocument();
  });

  it("reads a note once when an admin who's also Annie has the same text under each", () => {
    const same = "Mail from a mailbox that isn't synced shows only to the people on it.";
    api.home = { ...HOME, personas: ["admin", "annie"], releases: [{ ...RELEASE, notes: { admin: same, annie: same }, mine: [] }] };
    show(<TrainingLibraryPage />);
    expect(within(screen.getByRole("region", { name: "Releases" })).getAllByText(same)).toHaveLength(1);
    api.home = HOME;
  });
});

describe("the prompts", () => {
  it("shows no release note while What's new is paused, and still shows the Watchtower update", () => {
    api.paused = true;
    window.sessionStorage.clear();
    show(<WhatsNew />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    api.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
    window.sessionStorage.clear();
    show(<WhatsNew />);
    expect(within(screen.getByRole("dialog")).getByRole("link", { name: /Download Watchtower/ })).toBeInTheDocument();
    expect(screen.queryByText(/Your drafts/)).not.toBeInTheDocument();
    api.watchtower = undefined;
    api.paused = false;
  });

  it("reads a note once in What's new when an admin who's also Annie has the same text under each", () => {
    const same = "Partner pipeline filters: pick several and any one matches.";
    api.home = { ...HOME, personas: ["admin", "annie"], whats_new: [{ ...RELEASE, notes: { admin: same, annie: same } }] };
    show(<WhatsNew />);
    expect(within(screen.getByRole("dialog", { name: /What's new/ })).getAllByText(same)).toHaveLength(1);
    api.home = HOME;
  });

  it("shows what's new once a visit, and Later records it", () => {
    const first = show(<WhatsNew />);
    expect(screen.getByRole("dialog", { name: /What's new/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(api.later).toHaveBeenCalledWith("r1");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    first.unmount();
    show(<WhatsNew />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("puts an out-of-date Watchtower in What's new, with the download", () => {
    window.sessionStorage.clear();
    api.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
    show(<WhatsNew />);
    const dialog = screen.getByRole("dialog", { name: /What's new/ });
    expect(within(dialog).getByRole("region", { name: "Update Watchtower" })).toHaveTextContent("You're on 0.3.0, and the CRM needs 0.3.3");
    expect(within(dialog).getByRole("link", { name: /Download Watchtower/ })).toHaveAttribute("href", "https://drive.google.com/uc?export=download&id=file1");
    fireEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    api.watchtower = undefined;
  });

  it("shows it by itself with nothing new to say, and once a visit", () => {
    window.sessionStorage.clear();
    const home = api.home;
    api.home = { ...(home as object), whats_new: [] };
    api.watchtower = { update_required: true, min_version: "0.3.3", version: "0.3.0", download_url: "https://drive.google.com/uc?export=download&id=file1" };
    const first = show(<WhatsNew />);
    expect(screen.getByRole("dialog", { name: "Update Watchtower to 0.3.3" })).toBeInTheDocument();
    const later = api.later.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Later" }));
    expect(api.later.mock.calls.length).toBe(later);
    first.unmount();
    show(<WhatsNew />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    api.home = home;
    api.watchtower = undefined;
  });

  it("says what's still required", () => {
    show(<TrainingBanner />);
    expect(screen.getByRole("status")).toHaveTextContent("Training for this page:");
    expect(screen.getByRole("status")).toHaveTextContent("a 4-minute walkthrough on made-up data.");
    fireEvent.click(within(screen.getByRole("status")).getByRole("button", { name: /Start training/ }));
    expect(api.run).toHaveBeenCalledWith("rep-review-send", "let_me_try");
  });

  it("can be put away for the rest of the visit", () => {
    window.sessionStorage.clear();
    const first = show(<TrainingBanner />);
    fireEvent.click(within(screen.getByRole("status")).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    first.unmount();
    show(<TrainingBanner />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    window.sessionStorage.clear();
  });

  it("finds the help for this page", () => {
    show(<PageHelp />);
    fireEvent.click(screen.getByRole("button", { name: "Help for this page" }));
    expect(screen.getByRole("button", { name: /Pause a campaign by hand/ })).toBeInTheDocument();
  });
});

describe("Settings → Training", () => {
  it("reports by person, by simulation, by release and where people go wrong", () => {
    api.report = {
      users: [{ user_id: "u1", name: "Ada Rep", completed: ["rep-campaign-pause"], outstanding: ["rep-review-send"] }],
      simulations: [{ simulation_id: "rep-campaign-pause", started: 3, completed: 2 }],
      releases: [{ version: "v2.4", title: "Go-live", required: true, done: 1, people: 4 }],
      wrong_steps: [{ simulation_id: "rep-review-send", step: "s3", wrong_clicks: 7 }],
    };
    show(<TrainingSection canEdit me={{} as never} />);
    expect(screen.getByText("1 of 4 people finished")).toBeInTheDocument();
    expect(screen.getByText(/Still to do: Review and send today's drafts/)).toBeInTheDocument();
    expect(screen.getByText("2 completed, 3 started")).toBeInTheDocument();
    expect(screen.getByText("7 wrong clicks")).toBeInTheDocument();
  });
});
