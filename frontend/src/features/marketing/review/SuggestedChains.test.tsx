import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SuggestedChains } from "./SuggestedChains";
import { StandIn } from "./StandIn";

const preview = vi.fn();
const apply = vi.fn();
vi.mock("@/shared/api/generated/content/content", () => ({
  usePreviewSuggestedChains: () => ({ mutateAsync: preview, isPending: false }),
  useApplySuggestedChains: () => ({ mutateAsync: apply, isPending: false }),
}));

const team = [{ id: "u1", name: "Vinay" }, { id: "u2", name: "Raghav" }] as never;
const rows = [
  { kind: "page", state: "create", steps: [{ label: "Writer check", who: "the piece's author" }, { label: "Head approval", who: "the head of marketing" }], reason: null },
  { kind: "article", state: "skip", steps: [], reason: "It already has steps; they are left as they are." },
  { kind: "listing", state: "blocked", steps: [], reason: "Pick the SEO reviewer first." },
];

describe("SuggestedChains", () => {
  beforeEach(() => {
    preview.mockReset().mockResolvedValue({ kinds: rows });
    apply.mockReset().mockResolvedValue({ kinds: rows });
  });

  it("checks first, says what each kind would get, and only then fills in the empty ones", async () => {
    const onDone = vi.fn();
    render(<SuggestedChains team={team} onDone={onDone} />);
    const user = userEvent.setup();
    expect(screen.getByRole("button", { name: "Fill in the empty kinds" })).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Person for the SEO check"), "Vinay");
    await user.selectOptions(screen.getByLabelText("Person for the head approval"), "Raghav");
    await user.click(screen.getByRole("button", { name: "Check what it would do" }));
    expect(preview).toHaveBeenCalledWith({ data: { seo: "u1", head: "u2", keeper: null, final: null } });
    const list = screen.getByRole("list", { name: "What it would do" });
    expect(list).toHaveTextContent("Page: Will be filled in (the piece's author, then the head of marketing)");
    expect(list).toHaveTextContent("Article: Already has steps, left as is");
    expect(list).toHaveTextContent("Listing: Pick a person first Pick the SEO reviewer first.");
    await user.click(screen.getByRole("button", { name: "Fill in the empty kinds" }));
    expect(apply).toHaveBeenCalledWith({ data: { seo: "u1", head: "u2", keeper: null, final: null } });
    expect(onDone).toHaveBeenCalled();
  });
});

describe("StandIn", () => {
  const off = { from_person: null, to_person: null, kinds: [], away: false };

  it("needs who is away, who stands in and a kind before it can be switched on", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<StandIn value={off} team={team} busy={false} onSave={onSave} />);
    const user = userEvent.setup();
    expect(screen.getByRole("button", { name: "Switch on" })).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Who is away"), "Raghav");
    await user.selectOptions(screen.getByLabelText("Who stands in"), "Vinay");
    await user.click(screen.getByLabelText("Article"));
    await user.click(screen.getByRole("button", { name: "Switch on" }));
    expect(onSave).toHaveBeenCalledWith({ from_id: "u2", to_id: "u1", kinds: ["article"], away: true });
  });
});
