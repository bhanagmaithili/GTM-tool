import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DoIt } from "./DoIt";

const who = vi.hoisted(() => ({ canLookUp: true }));
vi.mock("@/shared/session/canLookUp", () => ({ useCanLookUp: () => who.canLookUp }));

describe("a suggested task's Do it", () => {
  it("tells a rep an admin can look it up when the task is a re-enrich, with no button", () => {
    who.canLookUp = false;
    render(<DoIt action="re_enrich_contact" onAccept={vi.fn()} />);
    expect(screen.getByText("An admin can look it up.")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("gives an admin the button on a re-enrich, and a rep the button on anything else", () => {
    const onAccept = vi.fn();
    who.canLookUp = true;
    const admin = render(<DoIt action="re_enrich_contact" onAccept={onAccept} />);
    fireEvent.click(screen.getByRole("button", { name: "Do it" }));
    expect(onAccept).toHaveBeenCalledTimes(1);
    admin.unmount();
    who.canLookUp = false;
    render(<DoIt action="retry_contact_call" onAccept={onAccept} />);
    expect(screen.getByRole("button", { name: "Do it" })).toBeInTheDocument();
  });
});
