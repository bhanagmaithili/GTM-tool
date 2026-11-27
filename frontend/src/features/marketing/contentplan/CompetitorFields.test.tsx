import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CompetitorFields } from "./CompetitorFields";
import type { SlotBrief } from "./planApi";
import { badAddresses } from "./planFilters";

const brief = (more: Partial<SlotBrief> = {}) => ({ topic: null, keyword_source: null, hand_keywords: [], reader: null, angle: null, cta: null, proof_points: [], notes: null, ...more }) as SlotBrief;

describe("Competitor web addresses", () => {
  it("shows one address per line and reports the lines as typed", () => {
    const onChange = vi.fn();
    render(<CompetitorFields brief={brief({ competitor_urls: ["https://rival.com"] })} onChange={onChange} />);
    const box = screen.getByLabelText("Competitor web addresses") as HTMLTextAreaElement;
    expect(box.value).toBe("https://rival.com");
    fireEvent.change(box, { target: { value: "https://rival.com\nhttps://docs.rival.com" } });
    expect(onChange).toHaveBeenLastCalledWith({ competitor_urls: ["https://rival.com", "https://docs.rival.com"] });
  });
  it("flags a line that is not a web address", () => {
    expect(badAddresses(["https://rival.com", "rival.com", "", "  "])).toEqual(["rival.com"]);
    render(<CompetitorFields brief={brief({ competitor_urls: ["rival.com"] })} onChange={() => {}} />);
    expect(screen.getByRole("alert").textContent).toContain("rival.com");
  });
});
