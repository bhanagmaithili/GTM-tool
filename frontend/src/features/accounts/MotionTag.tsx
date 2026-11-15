import { useQueryClient } from "@tanstack/react-query";

import { getGetAccountHistoryQueryKey, getGetAccountQueryKey, getListAccountsQueryKey, useChangeAccountMotion } from "@/shared/api/generated/accounts/accounts";
import type { AccountDetail, AccountOptions } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger, Tag, toast } from "@/shared/ui";

/** The account's motion as a tag in its header; admins and the account's AE pick another from the tag. */
export function MotionTag({ account, options, canChange }: { account: AccountDetail; options: AccountOptions | undefined; canChange: boolean }) {
  const queryClient = useQueryClient();
  const change = useChangeAccountMotion({
    mutation: {
      onSuccess: (saved) => {
        queryClient.setQueryData(getGetAccountQueryKey(account.id), saved);
        void queryClient.invalidateQueries({ queryKey: getGetAccountHistoryQueryKey(account.id) });
        void queryClient.invalidateQueries({ queryKey: getListAccountsQueryKey() });
        toast.success(saved.motion_label ? `Motion is now ${saved.motion_label}` : "Motion cleared");
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't change the motion"),
    },
  });
  const label = account.motion_label ?? account.motion;
  const tag = (
    <Tag color={account.motion ? "blue" : "gray"} className={canChange ? "cursor-pointer hover:opacity-80" : undefined}>
      {label ?? (canChange ? "Set motion" : "Motion not set")}
    </Tag>
  );
  if (!canChange) return label ? tag : null;
  return (
    <Menu>
      <MenuTrigger asChild>
        <button type="button" data-tour="account-motion" aria-label="Change motion" className="rounded-[5px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {tag}
        </button>
      </MenuTrigger>
      <MenuContent>
        {(options?.motions ?? []).map((option) => (
          <MenuItem key={option.value} disabled={change.isPending || option.value === account.motion} onSelect={() => change.mutate({ accountId: account.id, data: { motion: option.value as "M1" | "M2" | "M4" } })}>
            {option.label}
          </MenuItem>
        ))}
        {account.motion ? (
          <>
            <MenuSeparator />
            <MenuItem disabled={change.isPending} onSelect={() => change.mutate({ accountId: account.id, data: { motion: null } })}>
              Clear the motion
            </MenuItem>
          </>
        ) : null}
      </MenuContent>
    </Menu>
  );
}
