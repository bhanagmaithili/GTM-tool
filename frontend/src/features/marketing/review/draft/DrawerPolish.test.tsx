import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StructuredPreview } from "./StructuredPreview";
import { humanise, plain } from "./structured";

const ID = "3f2c1b9e-1a2b-4c3d-8e9f-0a1b2c3d4e5f";

describe("drawer polish", () => {
  it("hides an unfilled {UTM_LINK} placeholder, with the space before it", () => {
    expect(plain("Read more {UTM_LINK}")).toBe("Read more");
    expect(plain("Read more at https://beacon.li")).toBe("Read more at https://beacon.li");
  });
  it("labels body_md as Body", () => {
    expect(humanise("body_md")).toBe("Body");
    expect(humanise("what_beacon_did")).toBe("What Beacon did");
  });
  it("hides a bare asset id but keeps the stored text", () => {
    render(<StructuredPreview doc={{ title: "Listing", body_md: "Words here", asset_id: ID, assets: [ID] }} />);
    expect(screen.getByText("Body")).toBeTruthy();
    expect(screen.queryByText(ID)).toBeNull();
    expect(screen.queryByText("Asset ID")).toBeNull();
    expect(screen.queryByText("Assets")).toBeNull();
  });
  it("draws **bold** as bold text, never as HTML", () => {
    const { container } = render(<StructuredPreview doc={{ title: "T", body_md: "A **strong** claim <b>raw</b>" }} />);
    expect(container.querySelector("strong")?.textContent).toBe("strong");
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("<b>raw</b>");
    expect(container.textContent).not.toContain("**");
  });
});
