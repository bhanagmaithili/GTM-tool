import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Editor } from "@tiptap/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { cleanPastedHtml, wordCount } from "./editorStyle";
import { RichTextField } from "./RichTextField";

function Field({ initial, editorRef }: { initial: string; editorRef: React.MutableRefObject<Editor | null> }) {
  const [value, setValue] = useState(initial);
  return (<><RichTextField label="Draft" value={value} onChange={setValue} editorRef={editorRef} /><output data-testid="stored">{value}</output></>);
}
const stored = () => (screen.getByTestId("stored").textContent ?? "").trim(); // block marks end with a blank line
const mount = (initial: string) => {
  const ref = { current: null as Editor | null };
  render(<Field initial={initial} editorRef={ref} />);
  const selectAll = () => act(() => { ref.current?.commands.selectAll(); });
  return { ref, selectAll };
};

describe("the toolbar's actions", () => {
  it("Heading 2 from the text-style menu, and back to Paragraph", () => {
    const { selectAll } = mount("A title");
    selectAll();
    fireEvent.change(screen.getByLabelText("Text style"), { target: { value: "h2" } });
    expect(stored()).toBe("## A title");
    fireEvent.change(screen.getByLabelText("Text style"), { target: { value: "p" } });
    expect(stored()).toBe("A title");
  });
  it("Bold and Italic write Markdown marks", () => {
    const { selectAll } = mount("Plain words");
    selectAll();
    fireEvent.click(screen.getByRole("button", { name: "Bold" }));
    expect(stored()).toBe("**Plain words**");
    fireEvent.click(screen.getByRole("button", { name: "Italic" }));
    expect(stored()).toMatch(/^\*\*?\*?/);
  });
  it.each([["Bullets", "- One"], ["Numbered", "1. One"]])("%s makes a list written as Markdown", (name, expected) => {
    const { selectAll } = mount("One");
    selectAll();
    fireEvent.click(screen.getByRole("button", { name }));
    expect(stored()).toBe(expected);
  });
  it("a link from the address box", () => {
    const { selectAll } = mount("Read the guide");
    selectAll();
    fireEvent.click(screen.getByRole("button", { name: "Link" }));
    fireEvent.change(screen.getByLabelText("Link address"), { target: { value: "https://beacon.li/guide" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply link" }));
    expect(stored()).toBe("[Read the guide](https://beacon.li/guide)");
  });
  it("Undo takes the last change back and Redo puts it again; both start disabled", () => {
    const { selectAll } = mount("Words");
    expect((screen.getByRole("button", { name: "Undo" }) as HTMLButtonElement).disabled).toBe(true);
    selectAll();
    fireEvent.click(screen.getByRole("button", { name: "Bold" }));
    expect(stored()).toBe("**Words**");
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(stored()).toBe("Words");
    fireEvent.click(screen.getByRole("button", { name: "Redo" }));
    expect(stored()).toBe("**Words**");
  });
  it("Clear formatting removes marks", () => {
    const { selectAll } = mount("**Bold** and _slanted_");
    selectAll();
    fireEvent.click(screen.getByRole("button", { name: "Clear formatting" }));
    expect(stored()).toBe("Bold and slanted");
  });
  it("tooltips name the shortcuts", () => {
    mount("x");
    expect(screen.getByRole("button", { name: "Bold" }).getAttribute("title")).toBe("Bold (Ctrl/Cmd+B)");
    expect(screen.getByRole("button", { name: "Link" }).getAttribute("title")).toBe("Link (Ctrl/Cmd+K)");
  });
  it("the status line counts words and the tall canvas has the article typography", () => {
    mount("One two three four");
    expect(screen.getByText("4 words")).toBeTruthy();
    const canvas = screen.getByLabelText("Draft", { selector: ".ProseMirror" });
    expect(canvas.className).toContain("min-h-[60vh]"); // tall even when empty
    expect(canvas.className).toContain("max-w-[860px]"); // uses the available width, capped
  });
});

describe("paste cleanup and counting", () => {
  it("pasted HTML loses styles, classes, fonts and wrapper spans but keeps its words and structure", () => {
    expect(cleanPastedHtml('<div style="color:red"><span class="x">Hello</span> <b style="font-weight:700">world</b></div><p class="MsoNormal">Next</p>')).toBe("Hello <b>world</b><p>Next</p>");
  });
  it("words are counted by spaces", () => {
    expect([wordCount(""), wordCount("  "), wordCount("a b  c\nd")]).toEqual([0, 0, 4]);
  });
});

describe("the Image button", () => {
  const open = () => { const m = mount("Words"); fireEvent.click(screen.getByRole("button", { name: "Image" })); return m; };
  it("inserts an image from an https address and writes it as Markdown, with its description", () => {
    open();
    fireEvent.change(screen.getByLabelText("Image address"), { target: { value: "https://example.com/chart.png" } });
    fireEvent.change(screen.getByLabelText("Image description (alt text)"), { target: { value: "A chart" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert image" }));
    expect(stored()).toContain("![A chart](https://example.com/chart.png)");
    expect(screen.queryByLabelText("Image address")).toBeNull(); // the small form closes
  });
  it("refuses an address that is not https, says why, and changes nothing", () => {
    open();
    fireEvent.change(screen.getByLabelText("Image address"), { target: { value: "http://example.com/a.png" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert image" }));
    expect(screen.getByRole("alert").textContent).toContain("starts with https://");
    expect(stored()).toBe("Words");
    fireEvent.change(screen.getByLabelText("Image address"), { target: { value: "javascript:alert(1)" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert image" }));
    expect(stored()).toBe("Words");
  });
  it("an image already in the text shows in the Markdown source as ![alt](url)", () => {
    mount("Before\n\n![Logo](https://example.com/logo.png)\n\nAfter");
    fireEvent.click(screen.getByRole("button", { name: "Markdown source" }));
    expect((screen.getByLabelText("Draft (Markdown source)") as HTMLTextAreaElement).value).toContain("![Logo](https://example.com/logo.png)");
  });
});

describe("the Image button with the piece's own files", () => {
  const ID = "11111111-2222-3333-4444-555555555555";
  const mountWith = (initial: string, resolveImage?: (src: string) => Promise<string | null>) => {
    const ref = { current: null as Editor | null };
    function F() {
      const [value, setValue] = useState(initial);
      return (<><RichTextField label="Draft" value={value} onChange={setValue} editorRef={ref} imageFiles={[{ id: ID, name: "cover.png" }]} resolveImage={resolveImage} /><output data-testid="stored">{value}</output></>);
    }
    render(<F />);
    return ref;
  };
  it("lists the piece's image files first, and placing one writes ![name](crm-file:id)", () => {
    mountWith("Words");
    fireEvent.click(screen.getByRole("button", { name: "Image" }));
    const select = screen.getByLabelText("Image source") as HTMLSelectElement;
    expect([...select.options].map((o) => o.textContent)).toEqual(["cover.png", "A web address (https)"]);
    expect(screen.queryByLabelText("Image address")).toBeNull(); // a file needs no address
    fireEvent.click(screen.getByRole("button", { name: "Insert image" }));
    expect(stored()).toContain(`![cover](crm-file:${ID})`);
  });
  it("switching to a web address asks for it (https only)", () => {
    mountWith("Words");
    fireEvent.click(screen.getByRole("button", { name: "Image" }));
    fireEvent.change(screen.getByLabelText("Image source"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Image address"), { target: { value: "http://example.com/a.png" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert image" }));
    expect(screen.getByRole("alert").textContent).toContain("https://");
  });
  it("the editor draws a crm-file image from the resolver, and an image the resolver cannot find as a plain box", async () => {
    const resolve = (src: string) => Promise.resolve(src.includes(ID) ? "blob:from-crm" : null);
    mountWith(`![Cover](crm-file:${ID})\n\n![Lost](crm-file:00000000-0000-0000-0000-000000000000)`, resolve);
    await waitFor(() => expect(document.querySelector('.ProseMirror img[src="blob:from-crm"]')).toBeTruthy());
    expect(await screen.findByText("Image not found: Lost")).toBeTruthy();
    expect(stored()).toContain(`crm-file:${ID}`); // the stored text keeps the reference, never the blob
    expect(stored()).not.toContain("blob:");
  });
});

describe("the toolbar fits its width", () => {
  it("wraps onto a second row instead of being clipped or scrolling sideways, and the Source switch is always whole", () => {
    mount("Words");
    const bar = screen.getByRole("toolbar").parentElement!;
    expect(bar.className).toContain("flex-wrap");
    expect(bar.className).not.toContain("overflow-x-auto");
    expect(bar.className).not.toContain("flex-nowrap");
    expect(screen.getByRole("toolbar").className).toContain("flex-wrap");
    expect(screen.getByRole("button", { name: "Markdown source" }).textContent).toBe("Source");
  });
});

describe("the Image form tells a person the file option exists", () => {
  const withProps = (files: { id: string; name: string }[]) => {
    const ref = { current: null as Editor | null };
    function F() {
      const [value, setValue] = useState("Words");
      return <RichTextField label="Draft" value={value} onChange={setValue} editorRef={ref} imageFiles={files} resolveImage={() => Promise.resolve(null)} />;
    }
    render(<F />);
    fireEvent.click(screen.getByRole("button", { name: "Image" }));
  };
  it("with no files on the piece it says to attach one first", () => {
    withProps([]);
    expect(screen.getByText(/Attach a file on this piece first/)).toBeTruthy();
  });
  it("with files it does not say so (the menu lists them)", () => {
    withProps([{ id: "11111111-2222-3333-4444-555555555555", name: "cover.png" }]);
    expect(screen.queryByText(/Attach a file on this piece first/)).toBeNull();
    expect(screen.getByLabelText("Image source")).toBeTruthy();
  });
});

