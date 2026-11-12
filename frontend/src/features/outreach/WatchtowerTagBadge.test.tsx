import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { TooltipProvider } from "@/shared/ui";
import { LinkedInProgressLine } from "./LinkedInProgressLine";
import { tagWords } from "./linkedinProgress";
import { WatchtowerTagBadge } from "./WatchtowerTagBadge";

const NOW = new Date("2026-11-12T18:00:00Z");
const show = (item: object) =>
  render(
    <TooltipProvider>
      <WatchtowerTagBadge item={item} now={NOW} />
    </TooltipProvider>,
  );

describe("the Watchtower tag", () => {
  it("says each of the four states in the owner's words", () => {
    expect(tagWords({ watchtower_tag: { state: "confirmed", at: "2026-11-12T17:30:00Z" } }, NOW)).toMatch(/^Watchtower confirmed · \d{1,2}:\d{2}/);
    expect(tagWords({ watchtower_tag: { state: "waiting" } })).toBe("Waiting for Watchtower to confirm");
    expect(tagWords({ status: "checking", watchtower_tag: { state: "waiting" } })).toBe("Waiting for Watchtower to confirm");
    expect(tagWords({ status: "approved", watchtower_tag: { state: "waiting" } })).toBe("Opened, not sent yet: finish it on LinkedIn");
    expect(tagWords({ watchtower_tag: { state: "rep_word", why: "x" } })).toBe("Done on the rep's word");
    expect(tagWords({ watchtower_tag: { state: "rep_marked" } })).toBe("Marked sent by the rep");
  });

  it("shows nothing without a tag or a LinkedIn state", () => {
    const { container } = show({});
    expect(container).toBeEmptyDOMElement();
  });

  it("falls back to the LinkedIn state, and a just-seen confirmation beats a stale waiting tag", () => {
    expect(tagWords({ linkedin_state: "waiting_for_linkedin" })).toBe("Waiting for Watchtower to confirm");
    expect(tagWords({ watchtower_tag: { state: "waiting" }, linkedin_state: "confirmed", linkedin_confirmed_at: "2026-11-12T17:30:00Z" }, NOW)).toMatch(/^Watchtower confirmed/);
  });

  it("is one badge in the panel line, with the reason on the rep's word", () => {
    render(
      <TooltipProvider>
        <LinkedInProgressLine item={{ watchtower_tag: { state: "rep_word", why: "Settled on the rep's word (12 Nov)" } }} now={NOW} />
      </TooltipProvider>,
    );
    expect(screen.getAllByText("Done on the rep's word")).toHaveLength(1);
  });
});
