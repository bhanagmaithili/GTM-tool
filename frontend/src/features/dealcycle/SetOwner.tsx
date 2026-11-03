import { useQueryClient } from "@tanstack/react-query";

import { getGetDayReviewQueryKey, setDealOwner, useGetDayReview } from "@/shared/api/generated/deal-cycle/deal-cycle";
import type { PersonRef } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Menu, MenuContent, MenuItem, MenuTrigger, toast } from "@/shared/ui";

export const NO_OWNER = "No owner on this deal";

interface Props {
  dealId: string;
  dealName: string;
  variant?: "primary" | "secondary";
  /** Someone viewing as a leader sees it, greyed. */
  disabled?: boolean;
  /** Where the list already says the deal has no owner. */
  quiet?: boolean;
}

/** In place of a button that needs the deal's owner: says why, and lets whoever runs Day review give it one (spec 45.2). */
export function SetOwner({ dealId, dealName, variant = "secondary", disabled, quiet }: Props) {
  const queryClient = useQueryClient();
  const review = useGetDayReview({ query: { staleTime: 60_000 } });
  const choices = review.data?.owner_choices ?? [];
  const pick = async (person: PersonRef) => {
    try {
      await setDealOwner(dealId, { user_id: person.id });
      toast.success(`${person.name} owns ${dealName} now`);
      void queryClient.invalidateQueries({ queryKey: getGetDayReviewQueryKey() });
    } catch (error) {
      toast.error(isApiError(error) ? error.message : "That didn't save");
    }
  };
  return (
    <span className="flex flex-wrap items-center justify-end gap-2">
      {quiet ? null : <span className="text-xs text-fg-muted">{NO_OWNER}</span>}
      <Menu>
        <MenuTrigger asChild>
          <Button size="sm" variant={variant} disabled={disabled || !choices.length} aria-label={`Set owner on ${dealName}`}>
            Set owner
          </Button>
        </MenuTrigger>
        <MenuContent align="end" className="max-h-72 overflow-y-auto">
          {choices.map((person) => (
            <MenuItem key={person.id} onSelect={() => void pick(person)}>
              {person.name}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
    </span>
  );
}
