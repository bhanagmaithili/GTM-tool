import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WatchtowerEvents } from "./WatchtowerEvents";

describe("What Watchtower saw", () => {
  it("lists a rep's last events as words: when, the kind, the page and the result", () => {
    render(
      <WatchtowerEvents
        name="Dana"
        lines={[
          { at: "2026-11-05T11:59:00", kind: "verify", page: "messaging", result: "not_found", detail: "no invite on page", v: "2" },
          { at: "2026-11-05T11:00:00", kind: "start", page: null, result: null, detail: null, v: null },
        ]}
      />,
    );
    expect(screen.getByText("What Watchtower saw (2)")).toBeTruthy();
    const items = screen.getAllByRole("listitem").map((item) => item.textContent ?? "");
    expect(items[0]).toContain("verify on messaging: not found (no invite on page)");
    expect(items[1]).toContain("start");
  });

  it("shows nothing for a rep with no events", () => {
    const { container } = render(<WatchtowerEvents name="Dana" lines={[]} />);
    expect(container.firstChild).toBeNull();
  });
});
