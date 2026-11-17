import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ContentPieceDetail } from "@/shared/api/generated/model";
import { FindingPanel } from "./FindingPanel";

const piece = (finding: Record<string, unknown> | null | undefined) => ({ id: "p1", finding }) as unknown as ContentPieceDetail;
const finding = (extra: Record<string, unknown> = {}) => ({ id: "f1", title: "Broken pricing link", detail: "The link 404s", url: "https://beacon.li/pricing", status: "open", severity: "high", resolved_by_audit: false, ...extra });

describe("FindingPanel", () => {
  it("shows nothing for a piece with no finding", () => {
    const { container } = render(<FindingPanel piece={piece(null)} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the finding, its state and a link to the page", () => {
    render(<FindingPanel piece={piece(finding())} />);
    expect(screen.getByText("Broken pricing link")).toBeInTheDocument();
    expect(screen.getByText("Finding open")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the page" })).toHaveAttribute("href", "https://beacon.li/pricing");
    expect(screen.queryByText("Resolved by audit")).not.toBeInTheDocument();
  });

  it("tags a fix the audit closed", () => {
    render(<FindingPanel piece={piece(finding({ status: "fixed", resolved_by_audit: true }))} />);
    expect(screen.getByText("Resolved by audit")).toBeInTheDocument();
    expect(screen.getByText("Finding fixed")).toBeInTheDocument();
    expect(screen.getByText(/Nothing was published or sent/)).toBeInTheDocument();
  });

  it("makes no link of an address that is not http or https", () => {
    render(<FindingPanel piece={piece(finding({ url: "javascript:alert(1)" }))} />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
