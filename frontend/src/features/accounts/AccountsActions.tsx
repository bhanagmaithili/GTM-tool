import { useMutation } from "@tanstack/react-query";
import { Download, Ellipsis, History, ListChecks, Plus, RefreshCw, Sparkles, Upload, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import type { TeamMember } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { exportProspectsCsv, syncRecotap } from "@/shared/api/legacyAccounts";
import { datedFilename, downloadBlob } from "@/shared/lib/csv";
import { Button, Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, toast } from "@/shared/ui";
import { AddAccountDialog } from "./AddAccountDialog";
import { ImportAccountsDialog } from "./imports/ImportAccountsDialog";
import { ImportsSheet } from "./imports/ImportsSheet";
import { ReassignDialog } from "./ReassignDialog";
import { useRefreshAccounts } from "./useRefreshAccounts";

type Open = null | "add" | "import" | "imports" | "reassign";

interface Props {
  team: TeamMember[] | undefined;
  origin?: "marketing";
  /** Show one import's accounts. */
  onViewImport: (batchId: string) => void;
  /** The admin tools too; the marketing role only adds and imports Marketing Inbound accounts. */
  adminTools?: boolean;
}

/** Review queues, reassigning from a file, the sourced-prospects export, Recotap and company search: admins only. */
function AdminTools({ onReassign }: { onReassign: () => void }) {
  const navigate = useNavigate();
  const refresh = useRefreshAccounts();
  const recotap = useMutation({
    mutationFn: syncRecotap,
    onSuccess: () => {
      refresh();
      toast.success("Recotap synced", { description: "Intent scores and journey stages are up to date." });
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't reach Recotap"),
  });
  const prospects = useMutation({
    mutationFn: async () => downloadBlob(datedFilename("sourced-prospects"), await exportProspectsCsv()),
    onError: () => toast.error("Couldn't export the prospects"),
  });

  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" variant="ghost" aria-label="More account tools">
            <Ellipsis />
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem onSelect={() => navigate("/accounts/review")}>
            <ListChecks /> Needs review
          </MenuItem>
          <MenuItem onSelect={onReassign}>
            <Users /> Reassign from a file
          </MenuItem>
          <MenuItem disabled={prospects.isPending} onSelect={() => prospects.mutate()}>
            <Download /> Export sourced prospects
          </MenuItem>
          <MenuSeparator />
          <MenuItem disabled={recotap.isPending} onSelect={() => recotap.mutate()}>
            <RefreshCw /> Sync Recotap intent
          </MenuItem>
        </MenuContent>
      </Menu>
      <Button asChild size="sm">
        <Link to="/accounts/find">
          <Sparkles /> Find companies
        </Link>
      </Button>
    </>
  );
}

/**
 * Adding accounts (by hand or from a file), the imports, and the admin tools.
 * Links can open these: ?new=account&name=… and ?import=1.
 */
export function AccountsActions({ team, origin, onViewImport, adminTools = true }: Props) {
  const refresh = useRefreshAccounts();
  const [params, setParams] = useSearchParams();
  const linked: Open = params.get("new") === "account" ? "add" : params.get("import") === "1" ? "import" : null;
  const [open, setOpen] = useState<Open>(null);
  const showing = open ?? linked;
  const close = () => {
    setOpen(null);
    if (linked) {
      const next = new URLSearchParams(params);
      ["new", "name", "import"].forEach((key) => next.delete(key));
      setParams(next, { replace: true });
    }
  };

  return (
    <>
      <Button size="sm" onClick={() => setOpen("imports")}>
        <History /> Imports
      </Button>
      <Button size="sm" onClick={() => setOpen("import")}>
        <Upload /> Import
      </Button>
      {adminTools ? <AdminTools onReassign={() => setOpen("reassign")} /> : null}
      <Button size="sm" variant="primary" onClick={() => setOpen("add")}>
        <Plus /> Add account
      </Button>
      {showing === "add" ? <AddAccountDialog onClose={close} team={team} origin={origin} initialName={linked === "add" ? (params.get("name") ?? "") : ""} /> : null}
      {showing === "import" ? (
        <ImportAccountsDialog
          origin={origin}
          onClose={close}
          onImported={() => {
            close();
            refresh();
            setOpen("imports");
          }}
        />
      ) : null}
      {showing === "imports" ? (
        <ImportsSheet
          isAdmin
          origin={origin}
          onClose={close}
          onImport={() => setOpen("import")}
          onView={(batchId) => {
            close();
            onViewImport(batchId);
          }}
        />
      ) : null}
      {showing === "reassign" && adminTools ? <ReassignDialog onClose={close} /> : null}
    </>
  );
}
