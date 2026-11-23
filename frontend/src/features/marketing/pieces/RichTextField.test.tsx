import { act, fireEvent, render, screen } from "@testing-library/react";
import type { Editor } from "@tiptap/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DraftTabs } from "@/features/marketing/review/draft/DraftTabs";
import { RichTextField } from "./RichTextField";

function Field({ initial, editorRef }: { initial: string; editorRef?: React.MutableRefObject<Editor | null> }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <RichTextField label="Section 1 text" value={value} onChange={setValue} editorRef={editorRef} />
      <output data-testid="stored">{value}</output>
    </>
  );
}

const stored = () => screen.getByTestId("stored").textContent;
const mount = (initial: string) => {
  const ref = { current: null as Editor | null };
  render(<Field initial={initial} editorRef={ref} />);
  return ref;
};

describe("RichTextField", () => {
  it("opening a field never rewrites the stored text (raw HTML, underscores and padding stay as stored)", () => {
    const original = "Word _italic_ <div>raw</div>\n\n| a | b |\n|---|---|\n| 1 | 2 |";
    mount(original);
    expect(stored()).toBe(original);
  });

  it("an edit in the rich box is saved as Markdown with the Framer clean-up applied (no &amp;, no escaped markers)", () => {
    const ref = mount("Start.");
    act(() => {
      ref.current?.commands.insertContent(" Q&A on a_b [S:fact:12] and [x]");
    });
    const text = stored() ?? "";
    expect(text).toContain("Q&A on a_b [S:fact:12] and [x]");
    expect(text).not.toMatch(/&amp;|\\_|\\\[/);
  });

  it("bold from the toolbar is written as **bold**; the toolbar has only what Framer renders", () => {
    const ref = mount("Plain words");
    act(() => {
      ref.current?.commands.selectAll();
    });
    fireEvent.click(screen.getByRole("button", { name: "Bold" }));
    expect(stored()).toBe("**Plain words**");
    const labels = screen.getAllByRole("button").map((b) => b.getAttribute("aria-label"));
    expect(labels).toEqual(["Bold", "Italic", "Link", "Image", "Bullets", "Numbered", "Quote", "Table", "Rule", "Undo", "Redo", "Clear formatting", "Rich text", "Markdown source"]);
    expect(screen.getByRole("toolbar").parentElement!.className).toContain("sticky"); // one compact row that stays in view
  });

  it("a link is added from an address box and written as a Markdown link", () => {
    const ref = mount("Read the guide");
    act(() => {
      ref.current?.commands.selectAll();
    });
    fireEvent.click(screen.getByRole("button", { name: "Link" }));
    fireEvent.change(screen.getByLabelText("Link address"), { target: { value: "https://beacon.li/guide" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply link" }));
    expect(stored()).toBe("[Read the guide](https://beacon.li/guide)");
  });

  it("the Markdown source tab shows the stored text, an edit there is kept, and going back to rich text shows it", () => {
    const ref = mount("## One\n\nWords [S:fact:1].");
    fireEvent.click(screen.getByRole("button", { name: "Markdown source" }));
    const box = screen.getByLabelText("Section 1 text (Markdown source)") as HTMLTextAreaElement;
    expect(box.value).toBe("## One\n\nWords [S:fact:1].");
    fireEvent.change(box, { target: { value: "## One\n\nNew words [S:fact:1] <b>x</b>." } });
    expect(stored()).toBe("## One\n\nNew words [S:fact:1] <b>x</b>.");
    fireEvent.click(screen.getByRole("button", { name: "Rich text" }));
    expect(ref.current?.getText()).toContain("New words");
    expect(stored()).toBe("## One\n\nNew words [S:fact:1] <b>x</b>.");
  });

  it("a table, a titled link and a rule stay whole when the person edits another line", () => {
    const md = "Intro\n\n| A | B |\n| --- | --- |\n| 1 | [site](https://x.example \"T\") |\n\n---\n\nEnd";
    const ref = mount(md);
    act(() => {
      ref.current?.commands.insertContentAt(6, "X");
    });
    const text = stored() ?? "";
    expect(text).toContain('[site](https://x.example "T")');
    expect(text).toContain("---");
    expect(text).toMatch(/\| A\s+\| B\s+\|/);
  });
});

const BODY = JSON.stringify({ meta_title: "T", meta_description: "D", slug: "s", h1: "Head", answer_first: "Answer.", sections: [{ heading: "First", body_md: "Some text [S:fact:5]." }], faq: [{ question: "Why?", answer: "Because." }], cta: "Go" });

function Tabs({ rich }: { rich?: boolean }) {
  const [value, setValue] = useState(BODY);
  return (
    <>
      <DraftTabs kind="page" value={value} onChange={setValue} canEdit rich={rich} />
      <output data-testid="body">{value}</output>
    </>
  );
}
const openEdit = () => {
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Edit" }));
  fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
};

describe("DraftTabs with the new editor", () => {
  it("flag off (the default): the old plain boxes, no rich text anywhere", () => {
    render(<Tabs />);
    openEdit();
    expect(screen.getByLabelText("Section 1 text")).toBeInstanceOf(HTMLTextAreaElement);
    expect(screen.queryByRole("button", { name: "Rich text" })).not.toBeInTheDocument();
  });

  it("flag on: the answer, each section and each FAQ answer get the rich box with a source tab; headline, search fields and slug stay plain", () => {
    render(<Tabs rich />);
    openEdit();
    expect(screen.getAllByRole("button", { name: "Rich text" })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: "Markdown source" })).toHaveLength(3);
    expect(screen.getByLabelText("Headline (H1)")).toBeInstanceOf(HTMLInputElement);
    expect(screen.getByLabelText("Web address ending (slug)")).toBeInstanceOf(HTMLInputElement);
  });

  it("flag on: a change in the source tab writes the same JSON shape back, other keys kept, markers kept", () => {
    render(<Tabs rich />);
    openEdit();
    fireEvent.click(screen.getAllByRole("button", { name: "Markdown source" })[1]);
    fireEvent.change(screen.getByLabelText("Section 1 text (Markdown source)"), { target: { value: "Changed [S:fact:5] text." } });
    const body = JSON.parse(screen.getByTestId("body").textContent ?? "{}");
    expect(body.sections[0].body_md).toBe("Changed [S:fact:5] text.");
    expect(body.meta_title).toBe("T");
    expect(body.cta).toBe("Go");
  });
});
