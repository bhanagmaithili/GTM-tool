import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StagingLink } from "./StagingLink";

const show = (staging_link: string | null | undefined) => render(<StagingLink piece={{ staging_link } as never} />);

describe("StagingLink", () => {
  it("is a link that opens in a new tab for an https or http address", () => {
    show("https://staging.example.com/p/x");
    const link = screen.getByRole("link", { name: "Framer staging preview" });
    expect(link).toHaveAttribute("href", "https://staging.example.com/p/x");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
  });

  it("shows nothing for no address or an unsafe one", () => {
    for (const bad of [null, undefined, "", "javascript:alert(1)", "ftp://x.example.com", "//x.example.com"]) {
      const view = show(bad);
      expect(screen.queryByRole("link")).toBeNull();
      view.unmount();
    }
  });
});
