import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createRef } from "react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import MessageEditorCore from "./MessageEditorCore";
import type { MessageEditorHandle } from "./MessageEditor";

beforeAll(() => {
  // ProseMirror asks the browser where things are, which jsdom doesn't lay out.
  const rect = { x: 0, y: 0, top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0, toJSON: () => ({}) };
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  Range.prototype.getBoundingClientRect = () => rect;
  Element.prototype.scrollIntoView = vi.fn();
  document.elementFromPoint = () => null;
});

function show(value: string, onChange = vi.fn(), readOnly = false) {
  const ref = createRef<MessageEditorHandle>();
  const shown = render(<MessageEditorCore ref={ref} value={value} onChange={onChange} readOnly={readOnly} aria-label="Message" />);
  return { ...shown, ref, onChange };
}

describe("the message editor", () => {
  it("shows bold, links and lists as they'll read, without saying anything has changed", async () => {
    const { onChange } = show("Hi **Dana**,\n\nSee [the deck](https://x.example/d).\n\n- one\n- two");
    const box = await screen.findByRole("textbox", { name: "Message" });
    expect(box.querySelector("strong")?.textContent).toBe("Dana");
    expect(box.querySelector("a")?.getAttribute("href")).toBe("https://x.example/d");
    expect(box.querySelectorAll("li")).toHaveLength(2);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("offers bold, a link and the two lists, and no fonts or colours", () => {
    show("Hello");
    expect(screen.getAllByRole("button").map((button) => button.getAttribute("aria-label"))).toEqual(["Bold", "Link", "Bullet list", "Numbered list"]);
  });

  it("has no toolbar when the words can't change", () => {
    show("Hello", vi.fn(), true);
    expect(screen.queryByRole("toolbar")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Message" }).getAttribute("contenteditable")).toBe("false");
  });

  it("says what changed in the stored form", async () => {
    const { ref, onChange } = show("Hi Dana");
    act(() => ref.current?.insertAtCursor("{{first_name}}"));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(onChange.mock.calls[0][0]).toContain("{{first_name}}");
    expect(onChange.mock.calls[0][0]).toContain("Hi Dana");
  });

  it("takes new words from outside without calling them a change", async () => {
    const onChange = vi.fn();
    const { rerender } = render(<MessageEditorCore value="Old words" onChange={onChange} aria-label="Message" />);
    rerender(<MessageEditorCore value={"New **words**\n\nHere"} onChange={onChange} aria-label="Message" />);
    const box = await screen.findByRole("textbox", { name: "Message" });
    await waitFor(() => expect(box.querySelector("strong")?.textContent).toBe("words"));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("asks for a link's address in place, adding https when it's left out", async () => {
    const { onChange } = show("Hi Dana");
    fireEvent.click(screen.getByRole("button", { name: "Link" }));
    const address = screen.getByRole("textbox", { name: "Link address" });
    fireEvent.change(address, { target: { value: "beacon.li/video" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(onChange.mock.calls[0][0]).toContain("https://beacon.li/video");
    expect(screen.queryByRole("textbox", { name: "Link address" })).toBeNull();
  });
});
