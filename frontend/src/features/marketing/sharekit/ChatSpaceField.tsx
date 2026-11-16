import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { getGetShareKitQueryKey, usePutShareKitSettings } from "@/shared/api/generated/share-kit/share-kit";
import { Button, Input, toast } from "@/shared/ui";
import { errorText } from "./kit";

/** Which Chat space the kit is posted to, by the name it has in Settings > Notifications. Admins change it; saving posts nothing. */
export function ChatSpaceField({ name, isAdmin }: { name: string | null | undefined; isAdmin: boolean }) {
  const queryClient = useQueryClient();
  const save = usePutShareKitSettings();
  const [value, setValue] = useState(name ?? "");
  useEffect(() => setValue(name ?? ""), [name]);

  const submit = async () => {
    try {
      await save.mutateAsync({ data: { chat_space_name: value.trim() || null } });
      toast.success("Chat space saved");
      void queryClient.invalidateQueries({ queryKey: getGetShareKitQueryKey() });
    } catch (error) {
      toast.error(errorText(error, "That wasn't saved"));
    }
  };

  return (
    <section aria-label="Chat space" className="flex flex-col gap-2 rounded-lg border border-border bg-surface px-4 py-3">
      <p className="text-sm text-fg-muted">Post to Chat goes to the space named here (a space set up in Settings &gt; Notifications). Nothing posts by itself.</p>
      {isAdmin ? (
        <span className="flex flex-wrap items-center gap-2">
          <Input aria-label="Chat space name" value={value} placeholder="Space name" onChange={(event) => setValue(event.target.value)} className="max-w-xs" />
          <Button size="sm" loading={save.isPending} onClick={() => void submit()}>
            Save
          </Button>
        </span>
      ) : (
        <p className="text-sm">{name ? `Chat space: ${name}` : "No Chat space is named yet; an admin sets it here."}</p>
      )}
    </section>
  );
}
