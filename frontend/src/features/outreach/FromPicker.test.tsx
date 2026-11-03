import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DraftCard } from "@/shared/api/generated/model";
import { FromPicker } from "./FromPicker";

const api = vi.hoisted(() => ({ choose: vi.fn() }));
vi.mock("@/shared/api/generated/outreach/outreach", () => ({ chooseOutreachDraftFrom: api.choose }));

const card = (fields: Partial<DraftCard> = {}) =>
  ({
    id: "d1",
    sending_from: { kind: "outreach", email: "ada@beaconli.com", inbox_id: "a1" },
    from_choices: [
      { inbox_id: "a1", email: "ada@beaconli.com", kind: "alias", left_today: 27 },
      { inbox_id: "a2", email: "ada@beaconli.co", kind: "alias", left_today: 12 },
    ],
    ...fields,
  }) as DraftCard;

describe("The From on a card", () => {
  it("comes pre-selected by rotation, with what each has left today, and changing it is an override", async () => {
    api.choose.mockResolvedValue({});
    const onChanged = vi.fn();
    render(<FromPicker card={card()} readOnly={false} onChanged={onChanged} />);
    const select = screen.getByRole("combobox", { name: "From" }) as HTMLSelectElement;
    expect(select.value).toBe("a1");
    expect(screen.getByRole("option", { name: "ada@beaconli.co · 12 left today" })).toBeTruthy();
    fireEvent.change(select, { target: { value: "a2" } });
    await waitFor(() => expect(api.choose).toHaveBeenCalledWith("d1", { inbox_id: "a2" }));
    expect(onChanged).toHaveBeenCalled();
  });

  it("isn't there with one identity", () => {
    render(<FromPicker card={card({ from_choices: [] })} readOnly={false} onChanged={vi.fn()} />);
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});
