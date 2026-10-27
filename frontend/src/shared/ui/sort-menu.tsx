import { ArrowUpDown, Check } from "lucide-react";

import { Button } from "./button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "./overlay";

interface Props<T extends string> {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}

/** How a list is ordered; it sits at the right end of the counts line. */
export function SortMenu<T extends string>({ options, value, onChange }: Props<T>) {
  const label = options.find((option) => option.value === value)?.label ?? "Sort";
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="sm">
          <ArrowUpDown /> <span className="max-sm:hidden">{label}</span>
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>Sort by</MenuLabel>
        {options.map((option) => (
          <MenuItem key={option.value} onSelect={() => onChange(option.value)}>
            <Check className={option.value === value ? "" : "invisible"} />
            {option.label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
