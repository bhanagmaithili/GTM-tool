import { BarChart3, ChevronDown, Download, FileUp, PhoneCall, Plus } from "lucide-react";
import { Link } from "react-router-dom";

import { Button, Menu, MenuContent, MenuItem, MenuTrigger } from "@/shared/ui";

interface Props {
  marketing: boolean;
  exporting: boolean;
  canExport: boolean;
  onExport: () => void;
  /** Reps call down the page, so that's their one ink button. Everyone else's is Add. */
  rep: boolean;
  canAdd: boolean;
  canUpload: boolean;
  onAdd: () => void;
  onUpload: () => void;
  /** Absent for people who can't log calls. */
  onStartCalling?: () => void;
  callingDisabled: boolean;
}

/** The page's header buttons: at most one ink button, whoever you are. */
export function ProspectsActions({ marketing, exporting, canExport, onExport, rep, canAdd, canUpload, onAdd, onUpload, onStartCalling, callingDisabled }: Props) {
  return (
    <>
      {marketing ? (
        <Button asChild size="sm" variant="ghost">
          <Link to="/marketing-inbound">
            <BarChart3 /> <span className="max-sm:hidden">Marketing performance</span>
          </Link>
        </Button>
      ) : null}
      <Button size="sm" variant="secondary" className="max-sm:hidden" loading={exporting} disabled={!canExport} onClick={onExport}>
        <Download /> Export
      </Button>
      {canAdd && !rep ? (
        <Menu>
          <MenuTrigger asChild>
            <Button size="sm" variant="primary">
              <Plus /> Add <ChevronDown />
            </Button>
          </MenuTrigger>
          <MenuContent>
            <MenuItem onSelect={onAdd}>
              <Plus /> Add a person
            </MenuItem>
            {canUpload ? (
              <MenuItem onSelect={onUpload}>
                <FileUp /> Upload a file
              </MenuItem>
            ) : null}
          </MenuContent>
        </Menu>
      ) : null}
      {canAdd && rep ? (
        <Button size="sm" variant="secondary" onClick={onAdd}>
          <Plus /> <span className="max-sm:hidden">Add</span>
        </Button>
      ) : null}
      {onStartCalling ? (
        <Button size="sm" variant="primary" data-tour="prospects-start-calling" disabled={callingDisabled} onClick={onStartCalling} title="Call down everyone this list shows, one prospect after another" aria-label="Start calling">
          <PhoneCall /> <span className="max-sm:hidden">Start calling</span>
        </Button>
      ) : null}
    </>
  );
}
