import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetAccountTimelineQueryKey } from "@/shared/api/generated/timeline/timeline";
import { isApiError } from "@/shared/api/http";
import { addAccountNote } from "@/shared/api/legacyAccounts";
import { Button, Textarea, toast } from "@/shared/ui";

/** A note on the account itself (not on one prospect or deal); it shows in the account's activity. */
export function AccountNoteBox({ accountId }: { accountId: string }) {
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const add = useMutation({
    mutationFn: () => addAccountNote(accountId, body.trim()),
    onSuccess: () => {
      setBody("");
      void queryClient.invalidateQueries({ queryKey: getGetAccountTimelineQueryKey(accountId) });
      toast.success("Note added");
    },
    onError: (error) => toast.error(isApiError(error) ? error.message : "Couldn't add the note"),
  });
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (body.trim()) add.mutate();
      }}
    >
      <Textarea
        value={body}
        onChange={(event) => setBody(event.target.value)}
        placeholder="Add a note about the account: org changes, timing, what you heard…"
        aria-label="Note"
        rows={2}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && body.trim()) add.mutate();
        }}
      />
      {body.trim() ? (
        <div className="flex justify-end">
          <Button size="sm" variant="primary" type="submit" loading={add.isPending}>
            Add note
          </Button>
        </div>
      ) : null}
    </form>
  );
}
