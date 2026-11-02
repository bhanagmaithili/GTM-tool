import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getGetMyDayQueryKey } from "@/shared/api/generated/my-day/my-day";
import { updateDeal } from "@/shared/api/legacy";
import { formatDay } from "@/shared/lib/format";
import { Button, Input, Popover, PopoverContent, PopoverTrigger, toast } from "@/shared/ui";
import type { Ink } from "./shared";

function useRefresh() {
  const queryClient = useQueryClient();
  return () => void queryClient.invalidateQueries({ queryKey: getGetMyDayQueryKey() });
}

/** Say what's next without leaving the page: Enter saves it, and it's due in three business days like any other. */
export function NextStepButton({ dealId, dealName, ink, onSaved, label = "Add next step" }: { dealId: string; dealName: string; ink: Ink; onSaved?: () => void; label?: string }) {
  const refresh = useRefresh();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async () => {
    const nextStep = text.trim();
    if (!nextStep) return;
    setSaving(true);
    try {
      await updateDeal(dealId, { next_step: nextStep });
      toast.success("Next step saved", { description: "It's due in three business days unless you change it on the deal." });
      setOpen(false);
      setText("");
      refresh();
      onSaved?.();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The next step didn't save");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant={ink}>
          {label}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-3">
        <form
          className="flex items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <Input autoFocus aria-label={`Next step for ${dealName}`} placeholder="What happens next?" value={text} onChange={(event) => setText(event.target.value)} className="h-8" />
          <Button type="submit" size="sm" disabled={!text.trim()} loading={saving}>
            Save
          </Button>
        </form>
      </PopoverContent>
    </Popover>
  );
}

/** The forecast reads this date: set when the deal will really close. */
export function CloseDateInput({ deal, onSaved }: { deal: { id: string; name: string }; onSaved?: () => void }) {
  const refresh = useRefresh();
  const [date, setDate] = useState("");
  const [saving, setSaving] = useState(false);
  const save = async () => {
    if (!date) return;
    setSaving(true);
    try {
      await updateDeal(deal.id, { close_date: date });
      toast.success(`Close date set to ${formatDay(date)}`, { description: deal.name });
      refresh();
      onSaved?.();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The close date didn't save");
    } finally {
      setSaving(false);
    }
  };
  return (
    <form
      className="flex items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Input type="date" aria-label={`New close date for ${deal.name}`} className="h-8 w-40" value={date} onChange={(event) => setDate(event.target.value)} />
      <Button type="submit" size="sm" disabled={!date} loading={saving}>
        Save
      </Button>
    </form>
  );
}

export function CloseDateButton({ deal, ink }: { deal: { id: string; name: string }; ink: Ink }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="sm" variant={ink}>
          Set date
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="p-3">
        <CloseDateInput deal={deal} onSaved={() => setOpen(false)} />
      </PopoverContent>
    </Popover>
  );
}
