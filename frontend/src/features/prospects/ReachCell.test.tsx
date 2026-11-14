import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ProspectListItem } from "@/shared/api/generated/model";
import { TooltipProvider } from "@/shared/ui";
import { ReachCell } from "./ReachCell";

const linkedin = vi.fn();
vi.mock("@/features/reach/reach", () => ({ useReach: () => ({ email: vi.fn(), linkedin }) }));

const person = (extra: Partial<ProspectListItem>) => ({ id: "p1", name: "Dana Lee", email: null, phone: null, do_not_contact: false, linkedin_url: "https://www.linkedin.com/in/dana", timezone: null, timezone_source: null, ...extra }) as unknown as ProspectListItem;
const show = (p: ProspectListItem) => render(<TooltipProvider><ReachCell p={p} now={new Date()} /></TooltipProvider>);

describe("ReachCell LinkedIn icon", () => {
  it("is a plain link to the profile in a new tab, with no message box", () => {
    show(person({}));
    const link = screen.getByRole("link", { name: "Open LinkedIn profile" });
    expect(link).toHaveAttribute("href", "https://www.linkedin.com/in/dana");
    expect(link).toHaveAttribute("target", "_blank");
    link.click();
    expect(linkedin).not.toHaveBeenCalled();
  });

  it("is hidden with no address, and for Do not contact", () => {
    const { unmount } = show(person({ linkedin_url: null }));
    expect(screen.queryByRole("link", { name: "Open LinkedIn profile" })).toBeNull();
    unmount();
    show(person({ do_not_contact: true }));
    expect(screen.queryByRole("link", { name: "Open LinkedIn profile" })).toBeNull();
  });
});
