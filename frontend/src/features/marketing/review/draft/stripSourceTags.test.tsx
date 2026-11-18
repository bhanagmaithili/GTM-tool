import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "./DraftTabs";
import { stripSourceTags } from "./stripSourceTags";

const ID = "9f1c2d3e-0000-4000-8000-000000000001";
const TAGGED = JSON.stringify({
  meta_title: "Pillar pages",
  slug: "pillar",
  h1: "What a pillar page is",
  answer_first: `A pillar page covers one topic in depth [S:fact:${ID}].`,
  sections: [{ heading: "Why it works", body_md: `Readers stay longer [S:fact:${ID}] and share more [S:fact:${ID}][S:fact:${ID}].` }],
  faq: [{ question: "Is it worth it?", answer: `Yes, for most teams [S:fact:${ID}].` }],
  cta: "Book a demo",
});

function Harness() {
  const [value, setValue] = useState(TAGGED);
  return (
    <>
      <DraftTabs kind="page" value={value} onChange={setValue} canEdit />
      <output data-testid="body">{value}</output>
    </>
  );
}

describe("stripSourceTags", () => {
  it("removes a tag with the space before it and leaves the punctuation tidy", () => {
    expect(stripSourceTags(`One claim [S:fact:${ID}].`)).toBe("One claim.");
    expect(stripSourceTags(`Two [S:fact:a] [S:src:b] claims, here`)).toBe("Two claims, here");
    expect(stripSourceTags("No tags at all.")).toBe("No tags at all.");
    expect(stripSourceTags("A [link](https://beacon.li) stays.")).toBe("A [link](https://beacon.li) stays.");
  });
});

describe("Preview with source tags", () => {
  it("hides the tags in the answer, the sections and the FAQ answers, and keeps the stored draft as it was", () => {
    render(<Harness />);
    const preview = screen.getByLabelText("Draft preview");
    expect(preview).toHaveTextContent("A pillar page covers one topic in depth.");
    expect(preview).toHaveTextContent("Readers stay longer and share more.");
    expect(preview).toHaveTextContent("Yes, for most teams.");
    expect(preview.textContent).not.toContain("[S:");
    expect(screen.getByTestId("body").textContent).toBe(TAGGED);
  });

  it("still shows the real text, tags included, in the Edit tab", () => {
    render(<Harness />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    const values = screen.getAllByRole("textbox").map((box) => (box as HTMLInputElement | HTMLTextAreaElement).value);
    expect(values.some((v) => v.includes(`[S:fact:${ID}]`))).toBe(true);
    expect(screen.getByTestId("body").textContent).toBe(TAGGED);
  });
});
