import { Pause } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { FitAccountView } from "@/shared/api/generated/model";
import { Button, Tag } from "@/shared/ui";
import { PauseCampaignDialog } from "./PauseDialogs";

const peopleWords = (view: FitAccountView) => `${view.people} ${view.people === 1 ? "person is" : "people are"} still in a campaign there`;

/** What one account's card says. */
export function fitAccountWords(view: FitAccountView): { title: string; subtitle: string } {
  const waiting = view.steps_waiting ? `, ${view.steps_waiting} ${view.steps_waiting === 1 ? "step is" : "steps are"} held` : "";
  return { title: view.why, subtitle: `${peopleWords(view)}${waiting}. Nothing goes to them. Pause the account to stop it.` };
}

/** The button that pauses every campaign at the account (or holds it), through the usual Pause dialog and Annie's review. */
export function PauseAccountButton({ view, onChanged, ink = "primary" }: { view: FitAccountView; onChanged?: () => void; ink?: "primary" | "secondary" }) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  return (
    <>
      <Button size="sm" variant={ink} onClick={() => setOpen(true)}>
        <Pause aria-hidden className="size-3.5" /> Pause account
      </Button>
      {open ? (
        <PauseCampaignDialog
          target={{ companyId: view.company_id, name: view.company_name }}
          onClose={() => setOpen(false)}
          onDone={() => {
            setOpen(false);
            void queryClient.invalidateQueries();
            onChanged?.();
          }}
        />
      ) : null}
    </>
  );
}

/**
 * A Not a fit account with a campaign still running (10 Nov 2026): one card for the account, not one for each person and step. It comes up every day until the rep
 * pauses or holds the account, and is gone as soon as they do.
 */
export function FitAccounts({ accounts, onChanged }: { accounts: FitAccountView[]; onChanged: () => void }) {
  if (!accounts.length) return null;
  return (
    <section aria-label="Not a fit accounts" className="flex flex-col gap-2" data-tour="review-fit-accounts">
      <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
        Not a fit, still running <Tag className="tabular-nums">{accounts.length}</Tag>
      </h2>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">
        {accounts.map((view) => {
          const words = fitAccountWords(view);
          return (
            <li key={view.company_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1 basis-56">
                <Link to={`/accounts/${view.company_id}`} className="font-medium break-words text-fg hover:underline">
                  {words.title}
                </Link>
                <span className="block text-xs text-fg-muted">{words.subtitle}</span>
              </span>
              <PauseAccountButton view={view} onChanged={onChanged} />
            </li>
          );
        })}
      </ul>
    </section>
  );
}
