import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { getListSequencesQueryKey, useCreateSequence, useListSequenceTemplates } from "@/shared/api/generated/sequences/sequences";
import { isApiError } from "@/shared/api/http";
import { cn } from "@/shared/lib/cn";
import { Button, Dialog, Field, Input, Skeleton, Switch, toast } from "@/shared/ui";
import { KindStrip } from "./KindStrip";

/** A new sequence from a starting point (or blank): it opens as a draft to change before it goes live. */
export function NewSequenceDialog({ initialTemplate = "enterprise_outbound", onClose }: { initialTemplate?: string; onClose: () => void }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const templates = useListSequenceTemplates({ query: { staleTime: Infinity } });
  const [template, setTemplate] = useState(initialTemplate);
  const [name, setName] = useState("");
  const [shared, setShared] = useState(true);
  const create = useCreateSequence({
    mutation: {
      onSuccess: (created) => {
        void queryClient.invalidateQueries({ queryKey: getListSequencesQueryKey() });
        navigate(`/sequences/${created.id}`);
      },
      onError: (error) => toast.error(isApiError(error) ? error.message : "It wasn't created"),
    },
  });
  const chosen = templates.data?.find((t) => t.key === template);
  const fallbackName = chosen && chosen.key !== "blank" ? chosen.name : "";

  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title="New sequence"
      description="Start from a proven shape and change anything. It stays a draft until you publish it."
      className="w-[min(40rem,calc(100vw-2rem))]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            loading={create.isPending}
            disabled={!(name.trim() || fallbackName)}
            onClick={() => create.mutate({ data: { name: name.trim() || fallbackName, template, shared } })}
          >
            Create draft
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <div role="radiogroup" aria-label="Start from" className="grid gap-2 sm:grid-cols-2">
          {templates.isLoading
            ? Array.from({ length: 4 }, (_, index) => <Skeleton key={index} className="h-24" />)
            : templates.data?.map((t) => {
                const active = t.key === template;
                return (
                  <button
                    key={t.key}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setTemplate(t.key)}
                    className={cn(
                      "flex flex-col items-start gap-1.5 rounded-lg border px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      active ? "border-accent bg-accent-soft" : "border-line hover:border-fg-subtle/50",
                    )}
                  >
                    <span className="text-sm font-medium text-fg">{t.key === "blank" ? "Start blank" : t.name}</span>
                    <span className="text-xs text-fg-muted">{t.summary}</span>
                    {t.kinds.length ? (
                      <span className="flex items-center gap-2">
                        <KindStrip kinds={t.kinds} />
                        <span className="text-xs text-fg-subtle">{t.kinds.length} steps</span>
                      </span>
                    ) : null}
                  </button>
                );
              })}
        </div>
        <Field label="Name">
          <Input value={name} onChange={(event) => setName(event.target.value)} placeholder={fallbackName || "Q4 cold outbound, EMEA"} maxLength={200} autoFocus />
        </Field>
        <label className="flex items-center justify-between gap-3 text-sm text-fg">
          <span>
            Share with the team
            <span className="block text-xs text-fg-muted">{shared ? "Everyone can use it; only you or an admin change it." : "Only you see it."}</span>
          </span>
          <Switch label="Share with the team" checked={shared} onChange={setShared} />
        </label>
      </div>
    </Dialog>
  );
}
