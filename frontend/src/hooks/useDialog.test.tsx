import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { useDialog } from "./useDialog";

function Dialog({ onClose, label = "Dialog" }: { onClose: () => void; label?: string }) {
  const ref = useDialog<HTMLDivElement>(onClose);
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1}>
      <button type="button">{label} first</button>
      <input aria-label={`${label} field`} />
      <button type="button">{label} last</button>
    </div>
  );
}

function Harness({ onClose = () => {} }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>Open</button>
      {open && <Dialog onClose={() => { onClose(); setOpen(false); }} />}
    </div>
  );
}

describe("useDialog", () => {
  it("moves focus in on open and returns it to the opener on close", () => {
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open" });
    opener.focus();
    fireEvent.click(opener);

    expect(screen.getByRole("dialog")).toHaveFocus();
    expect(document.documentElement).toHaveAttribute("data-dialog-open");

    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(opener).toHaveFocus();
    expect(document.documentElement).not.toHaveAttribute("data-dialog-open");
  });

  it("keeps Tab inside the dialog", () => {
    render(<Dialog onClose={() => {}} />);
    const first = screen.getByRole("button", { name: "Dialog first" });
    const last = screen.getByRole("button", { name: "Dialog last" });

    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(first).toHaveFocus();

    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(last).toHaveFocus();
  });

  it("does not close while the user is typing in a field", () => {
    const onClose = vi.fn();
    render(<Dialog onClose={onClose} />);
    const field = screen.getByRole("textbox", { name: "Dialog field" });
    field.focus();
    fireEvent.keyDown(field, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("leaves keys alone while focus is in another overlay it opened", () => {
    const onClose = vi.fn();
    render(
      <>
        <Dialog onClose={onClose} />
        {/* e.g. ReplyComposer, rendered next to the drawer panel, not in it */}
        <div><button type="button">Composer send</button></div>
      </>,
    );
    const send = screen.getByRole("button", { name: "Composer send" });
    send.focus();
    fireEvent.keyDown(send, { key: "Tab" });
    expect(send).toHaveFocus();
    fireEvent.keyDown(send, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("lets only the top-most dialog handle Escape", () => {
    const closeOuter = vi.fn();
    const closeInner = vi.fn();
    render(
      <>
        <Dialog onClose={closeOuter} label="Outer" />
        <Dialog onClose={closeInner} label="Inner" />
      </>,
    );
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(closeInner).toHaveBeenCalledTimes(1);
    expect(closeOuter).not.toHaveBeenCalled();
  });
});
