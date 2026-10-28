import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { NumberField } from "./fields";

/** The field as a settings card holds it: what it reports becomes its value. */
function Held({ start, onChange, ...rest }: { start: number; onChange: (n: number) => void; min: number; max: number; step?: number; label: string }) {
  const [value, setValue] = useState(start);
  return (
    <NumberField
      {...rest}
      value={value}
      onChange={(n) => {
        setValue(n);
        onChange(n);
      }}
    />
  );
}

describe("NumberField", () => {
  it("takes half hours where the setting allows them, and keeps them when you leave the box", async () => {
    const onChange = vi.fn();
    render(<Held label="Working hours to reach out" start={4} min={0.5} max={48} step={0.5} onChange={onChange} />);
    const box = screen.getByLabelText("Working hours to reach out");

    await userEvent.clear(box);
    await userEvent.type(box, "0.5");
    expect(onChange).toHaveBeenLastCalledWith(0.5);
    fireEvent.blur(box);
    expect(onChange).toHaveBeenLastCalledWith(0.5);
    expect(box).toHaveValue(0.5);

    await userEvent.clear(box);
    await userEvent.type(box, "1.3");
    fireEvent.blur(box);
    // Settles on the nearest half hour, never on a whole one it wasn't asked for.
    expect(onChange).toHaveBeenLastCalledWith(1.5);
  });

  it("still takes whole numbers only by default", async () => {
    const onChange = vi.fn();
    render(<Held label="Days" start={7} min={1} max={365} onChange={onChange} />);
    const box = screen.getByLabelText("Days");

    await userEvent.clear(box);
    await userEvent.type(box, "2.5");
    expect(onChange).not.toHaveBeenCalledWith(2.5);
    fireEvent.blur(box);
    expect(onChange).toHaveBeenLastCalledWith(3);
  });
});
