import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { DraftTabs } from "./DraftTabs";

const BODY = JSON.stringify({ meta_title: "Title", meta_description: "Desc", slug: "my-page", h1: "The headline", answer_first: "Answer up front.", sections: [{ heading: "First", body_md: "Some **bold** text and cuts onboarding by 90%." }], faq: [{ question: "Why?", answer: "Because." }], cta: "Book a demo" });

function Harness({ canEdit = true, original, highlights }: { canEdit?: boolean; original?: string; highlights?: string[] }) {
  const [value, setValue] = useState(BODY);
  return (
    <>
      <DraftTabs kind="page" value={value} onChange={setValue} canEdit={canEdit} original={original} highlights={highlights} />
      <output data-testid="body">{value}</output>
    </>
  );
}

describe("DraftTabs", () => {
  it("opens on the Preview: headline, answer first, section, question, call to action and the search card", () => {
    render(<Harness />);
    expect(screen.getByRole("heading", { name: "The headline" })).toBeInTheDocument();
    expect(screen.getByText("Answer up front.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "First" })).toBeInTheDocument();
    expect(screen.getByText("Why?")).toBeInTheDocument();
    expect(screen.getByText(/Call to action: Book a demo/)).toBeInTheDocument();
    expect(screen.getByLabelText("How it may look in search")).toHaveTextContent("beacon.li/my-page");
    expect(screen.getByLabelText("How it may look in search")).toHaveTextContent("Title");
  });

  it("shows no Edit tab to someone who cannot edit", () => {
    render(<Harness canEdit={false} />);
    expect(screen.queryByRole("tab", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Preview" })).toBeInTheDocument();
  });

  it("editing a field writes the same JSON shape back, with the other keys kept", async () => {
    render(<Harness />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.change(await screen.findByLabelText("Headline (H1)"), { target: { value: "A new headline" } });
    const saved = JSON.parse(screen.getByTestId("body").textContent ?? "");
    expect(saved.h1).toBe("A new headline");
    expect(saved.sections[0].body_md).toContain("cuts onboarding");
    expect(saved.faq[0].question).toBe("Why?");
  });

  it("counts the search title and description characters and limits the questions to five", async () => {
    render(<Harness />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    expect(await screen.findByText("5 of 60 characters")).toBeInTheDocument();
    expect(screen.getByText("4 of 160 characters")).toBeInTheDocument();
    for (let i = 0; i < 4; i += 1) fireEvent.click(screen.getByRole("button", { name: "Add a question" }));
    expect(screen.getByRole("button", { name: "Add a question" })).toBeDisabled();
    expect(screen.getByText("Up to 5 questions.")).toBeInTheDocument();
  });

  it("adds, moves and removes sections", async () => {
    render(<Harness />);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(await screen.findByRole("button", { name: "Add a section" }));
    expect(JSON.parse(screen.getByTestId("body").textContent ?? "").sections).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "Move up" })[1]);
    expect(JSON.parse(screen.getByTestId("body").textContent ?? "").sections[1].heading).toBe("First");
    fireEvent.click(screen.getAllByRole("button", { name: "Remove section" })[0]);
    expect(JSON.parse(screen.getByTestId("body").textContent ?? "").sections).toHaveLength(1);
  });

  it("Replace brings back the agent's original, and only shows when the draft differs", async () => {
    const original = JSON.stringify({ h1: "Original", sections: [{ heading: "S", body_md: "B" }] });
    render(<Harness original={original} />);
    fireEvent.click(screen.getByRole("button", { name: "Replace with the agent's original draft" }));
    expect(screen.getByTestId("body").textContent).toBe(original);
    expect(screen.queryByRole("button", { name: /Replace with/ })).not.toBeInTheDocument();
  });

  it("marks a flagged quote in the Preview; a quote that is not there marks nothing", () => {
    const { container, rerender } = render(<Harness highlights={["cuts onboarding by 90%", "not in the text at all"]} />);
    expect(container.querySelector("mark")).toHaveTextContent("cuts onboarding by 90%");
    rerender(<Harness highlights={["not in the text at all"]} />);
    expect(container.querySelector("mark")).toBeNull();
  });

  it("keeps a body that is not a JSON draft as the plain text box", () => {
    const onChange = vi.fn();
    render(<DraftTabs kind="page" value="Just plain words" onChange={onChange} canEdit original={null} />);
    expect(screen.queryByRole("tab", { name: "Preview" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByDisplayValue("Just plain words"), { target: { value: "More words" } });
    expect(onChange).toHaveBeenCalledWith("More words");
  });

  it("shows the questions once: a body section headed FAQ is left out of the Preview when faq[] has pairs, but Edit still lists it", () => {
    const body = JSON.stringify({ h1: "H", sections: [{ heading: "First", body_md: "Text." }, { heading: "FAQ", body_md: "### Why?\n\nBecause." }], faq: [{ question: "Why?", answer: "Because." }] });
    render(<DraftTabs kind="page" value={body} onChange={vi.fn()} canEdit />);
    expect(screen.getAllByText("Why?")).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "FAQ" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Questions and answers" })).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
    fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    expect(screen.getByDisplayValue("FAQ")).toBeInTheDocument();
  });

  it("keeps a FAQ-headed section when the draft has no faq[]", () => {
    const body = JSON.stringify({ h1: "H", sections: [{ heading: "FAQs", body_md: "Only here." }] });
    render(<DraftTabs kind="page" value={body} onChange={vi.fn()} canEdit={false} />);
    expect(screen.getByRole("heading", { name: "FAQs" })).toBeInTheDocument();
    expect(screen.getByText("Only here.")).toBeInTheDocument();
  });

  it("shows cta_blocks from the real shape: a URL route is a link, a path goes to the website, 'end' comes last, 'top' right after the answer", () => {
    const real = JSON.stringify({
      meta_title: "T", slug: "s", h1: "Real headline", answer_first: "Answer.", sections: [{ h2: "What it does", body_md: "It plans." }], faq: [{ q: "What is it?", a: "A platform." }],
      cta_blocks: [{ position: "end", text: "See it in action", route: "https://www.beacon.li/demo" }, { position: "top", text: "Start here", route: "/start" }, { position: "end", text: "Just words", route: "soon" }], internal_links: [], schema_hint: "Article",
    });
    render(<DraftTabs kind="page" value={real} onChange={vi.fn()} canEdit={false} />);
    expect(screen.getByRole("heading", { name: "What it does" })).toBeInTheDocument();
    expect(screen.getByText("What is it?")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See it in action" })).toHaveAttribute("href", "https://www.beacon.li/demo");
    expect(screen.getByRole("link", { name: "Start here" })).toHaveAttribute("href", "https://beacon.li/start");
    expect(screen.queryByRole("link", { name: "Just words" })).not.toBeInTheDocument();
    expect(screen.getByText(/Just words/)).toBeInTheDocument();
    const blocks = screen.getAllByLabelText("Call to action").map((el) => el.textContent ?? "");
    expect(blocks[0]).toContain("Start here");
    expect(blocks[1]).toContain("See it in action");
  });

  it("does not show a call to action twice when its sentence is already in the page, and a symbolic route stays words only", () => {
    const sentence = "Request a demo to see how Beacon can execute implementation work inside your product.";
    const real = JSON.stringify({
      h1: "H", answer_first: "Answer.", sections: [{ h2: "See how execution fits your implementation process", body_md: `${sentence} It plugs in.` }], faq: [],
      cta_blocks: [{ position: "End of page", text: sentence, route: "demo_request" }, { position: "End of page", text: "Talk to sales", route: "demo_request" }],
    });
    render(<DraftTabs kind="page" value={real} onChange={vi.fn()} canEdit={false} />);
    expect(screen.getAllByText(new RegExp(sentence.slice(0, 40))).length).toBe(1); // in the section only
    expect(screen.getAllByLabelText("Call to action")).toHaveLength(1);
    expect(screen.getByLabelText("Call to action")).toHaveTextContent("Talk to sales");
    expect(screen.queryByText(/demo_request/)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Talk to sales" })).not.toBeInTheDocument();
  });
});
