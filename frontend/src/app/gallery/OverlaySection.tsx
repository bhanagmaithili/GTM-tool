import { Building2, Copy, Handshake, Mail, MoreHorizontal, Phone, Trash2, UserPlus } from "lucide-react";
import { useState } from "react";

import {
  Button,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  Dialog,
  Field,
  Input,
  Kbd,
  Menu,
  MenuContent,
  MenuItem,
  MenuLabel,
  MenuSeparator,
  MenuTrigger,
  PersonPicker,
  Popover,
  PopoverContent,
  PopoverTrigger,
  Tooltip,
} from "@/shared/ui";
import { TEAM } from "./fixtures";
import { Row, Section } from "./parts";

export function OverlaySection() {
  const [dialog, setDialog] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [palette, setPalette] = useState(false);
  const [owner, setOwner] = useState<string | null>("2");
  const [ownerOpen, setOwnerOpen] = useState(false);
  return (
    <Section id="overlays" title="Overlays" description="Dialogs, sheets, menus, popovers and tooltips on Radix: focus is trapped, Escape closes, and each opens from where you clicked.">
      <Row label="Dialog and sheet">
        <Button onClick={() => setDialog(true)}>Open dialog</Button>
        <Button onClick={() => setSheet(true)}>Open side sheet</Button>
        <Button onClick={() => setPalette(true)}>
          Open command palette <Kbd className="ml-1">⌘K</Kbd>
        </Button>
      </Row>
      <Row label="Menu">
        <Menu>
          <MenuTrigger asChild>
            <Button size="icon" aria-label="More actions">
              <MoreHorizontal />
            </Button>
          </MenuTrigger>
          <MenuContent align="start">
            <MenuLabel>Prospect</MenuLabel>
            <MenuItem>
              <Mail /> Log an email
            </MenuItem>
            <MenuItem>
              <Phone /> Log a call
            </MenuItem>
            <MenuItem disabled>
              <Handshake /> Convert to deal (disabled)
            </MenuItem>
            <MenuSeparator />
            <MenuItem>
              <Copy /> Copy link
            </MenuItem>
            <MenuItem className="text-danger [&_svg]:text-danger">
              <Trash2 /> Delete prospect
            </MenuItem>
          </MenuContent>
        </Menu>
        <Menu>
          <MenuTrigger asChild>
            <Button variant="primary" size="sm">
              <UserPlus /> Create
            </Button>
          </MenuTrigger>
          <MenuContent align="start" className="w-60">
            <MenuItem className="h-auto py-1.5">
              <Handshake />
              <span className="flex min-w-0 flex-col">
                <span>Deal</span>
                <span className="truncate text-xs text-fg-muted">Add a pipeline opportunity</span>
              </span>
            </MenuItem>
            <MenuItem className="h-auto py-1.5">
              <Building2 />
              <span className="flex min-w-0 flex-col">
                <span>Account</span>
                <span className="truncate text-xs text-fg-muted">Find companies to work</span>
              </span>
            </MenuItem>
          </MenuContent>
        </Menu>
      </Row>
      <Row label="Popover" hint="an owner picker">
        <Popover open={ownerOpen} onOpenChange={setOwnerOpen}>
          <PopoverTrigger asChild>
            <Button size="sm">Owner: {TEAM.find((person) => person.id === owner)?.name ?? "Unassigned"}</Button>
          </PopoverTrigger>
          <PopoverContent className="w-60">
            <PersonPicker
              people={TEAM}
              currentId={owner}
              preferRole="sdr"
              onPick={(id) => {
                setOwner(id);
                setOwnerOpen(false);
              }}
            />
          </PopoverContent>
        </Popover>
      </Row>
      <Row label="Tooltip" hint="hover or focus">
        {(["top", "right", "bottom", "left"] as const).map((side) => (
          <Tooltip key={side} content={`Opens on the ${side}`} side={side}>
            <Button size="sm" variant="ghost">
              {side}
            </Button>
          </Tooltip>
        ))}
      </Row>

      <Dialog
        open={dialog}
        onOpenChange={setDialog}
        title="Move Acme to Proposal?"
        description="The AE gets an email, and the deal's next step is due in three business days."
        footer={
          <>
            <Button onClick={() => setDialog(false)}>Cancel</Button>
            <Button variant="primary" onClick={() => setDialog(false)}>
              Move deal
            </Button>
          </>
        }
      >
        <Field label="Next step">
          <Input placeholder="Send the proposal to their CFO" />
        </Field>
      </Dialog>
      <Dialog open={sheet} onOpenChange={setSheet} side="right" title="Acme Corp" description="Software · 240 employees · Bengaluru">
        <div className="flex flex-col gap-3 py-2 text-sm text-fg-muted">
          <p>Side sheets hold a record or a long form without leaving the page underneath.</p>
          <Field label="Website">
            <Input defaultValue="acme.example" />
          </Field>
        </div>
      </Dialog>
      <CommandDialog open={palette} onOpenChange={setPalette} label="Search">
        <CommandInput placeholder="Search deals, prospects and accounts…" />
        <CommandList>
          <CommandEmpty>No results.</CommandEmpty>
          <CommandGroup heading="Go to">
            <CommandItem>My day</CommandItem>
            <CommandItem>Pipeline</CommandItem>
            <CommandItem>Prospects</CommandItem>
          </CommandGroup>
          <CommandSeparator />
          <CommandGroup heading="Create">
            <CommandItem>New deal</CommandItem>
            <CommandItem>New task</CommandItem>
          </CommandGroup>
        </CommandList>
      </CommandDialog>
    </Section>
  );
}
