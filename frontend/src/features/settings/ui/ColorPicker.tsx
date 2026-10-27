import type { PicklistOptionColor } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { Popover, PopoverContent, PopoverTrigger, Tag } from "@/shared/ui";

const COLORS: PicklistOptionColor[] = ["gray", "blue", "green", "amber", "red", "purple", "pink", "teal", "orange"];

/** A colour from the design system's tag palette, picked from swatches. */
export function ColorPicker({ value, onChange, disabled }: { value: PicklistOptionColor; onChange: (color: PicklistOptionColor) => void; disabled?: boolean }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          aria-label={`Colour: ${value}`}
          className="mt-1 shrink-0 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default"
        >
          <Tag color={value} className="h-6 w-7 justify-center px-0">
            Aa
          </Tag>
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-2">
        <div className="grid grid-cols-3 gap-1.5">
          {COLORS.map((color) => (
            <button
              key={color}
              type="button"
              onClick={() => onChange(color)}
              aria-pressed={color === value}
              className="rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Tag color={color} className={cn("w-full justify-center capitalize", color === value && "ring-2 ring-fg/40")}>
                {color}
              </Tag>
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
