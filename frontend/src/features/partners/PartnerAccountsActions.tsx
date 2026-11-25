import { ChevronDown, Plus, Upload } from "lucide-react";
import { useState } from "react";

import type { PartnerPerson } from "@/shared/api/generated/model";
import { Button, Menu, MenuContent, MenuItem, MenuTrigger } from "@/shared/ui";
import { AddPartnerAccountDialog } from "./AddPartnerAccountDialog";
import { ImportPartnerAccountsDialog } from "./ImportPartnerAccountsDialog";

/** Importing and adding partner accounts, beside Export, as Sales has them on its Accounts page. */
export function PartnerAccountsActions({ team }: { team: PartnerPerson[] }) {
  const [open, setOpen] = useState<null | "add" | "import">(null);
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm">
            Import <ChevronDown />
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem onSelect={() => setOpen("import")}>
            <Upload /> Import a file
          </MenuItem>
        </MenuContent>
      </Menu>
      <Button size="sm" variant="primary" onClick={() => setOpen("add")}>
        <Plus /> Add account
      </Button>
      {open === "add" ? <AddPartnerAccountDialog team={team} onClose={() => setOpen(null)} /> : null}
      {open === "import" ? <ImportPartnerAccountsDialog onClose={() => setOpen(null)} /> : null}
    </>
  );
}
