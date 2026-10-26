import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import RichTextField from "./RichTextField";
import { sameRichText } from "./richText";

it("shows the sanitized note without loading the editor", () => {
  const { container } = render(
    <RichTextField value={'<p><strong>Budget</strong> confirmed</p><img src=x onerror="alert(1)">'} onChange={() => {}} label="Description" />,
  );
  expect(screen.getByRole("textbox", { name: "Description" })).toHaveTextContent("Budget confirmed");
  expect(container.querySelector("img")?.getAttribute("onerror")).toBeFalsy();
  expect(container.querySelector(".tiptap")).toBeNull();
});

it("renders legacy plain-text notes and the placeholder", () => {
  const { rerender } = render(<RichTextField value={"Line one\nLine two"} onChange={() => {}} label="Notes" />);
  expect(screen.getByRole("textbox", { name: "Notes" })).toHaveTextContent("Line oneLine two");
  rerender(<RichTextField value="" onChange={() => {}} placeholder="Add notes about this deal…" />);
  expect(screen.getByText("Add notes about this deal…")).toBeInTheDocument();
});

it("swaps in the editor on first focus", async () => {
  const onChange = vi.fn();
  const { container } = render(<RichTextField value="<p>Existing note</p>" onChange={onChange} label="Description" />);
  fireEvent.focus(screen.getByRole("textbox", { name: "Description" }));
  await waitFor(() => expect(container.querySelector(".tiptap")).toHaveTextContent("Existing note"));
});

it("treats an unedited note as unchanged", () => {
  expect(sameRichText("<p>Existing note</p>", "<p>Existing note</p>")).toBe(true);
  expect(sameRichText("Plain & old", "<p>Plain &amp; old</p>")).toBe(true);
  expect(sameRichText(null, "")).toBe(true);
  expect(sameRichText("<p></p>", null)).toBe(true);
  expect(sameRichText("<p>Old</p>", "<p>New</p>")).toBe(false);
});
