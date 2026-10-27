import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { isApiError } from "@/shared/api/http";
import { reportSchedule, setReportSchedule, type ReportKey, type Schedule } from "@/shared/api/legacyReports";
import { toast } from "@/shared/ui";
import { useDraft } from "../useDraft";

// Written by the send task, never by a save.
const BOOKKEEPING = new Set(["last_scheduled_send_key", "last_scheduled_send_at"]);

/** One report's schedule: the server copy, the edits, whether every address is valid, and a save that sends only what changed. */
export function useSchedule<T extends Schedule>(report: ReportKey, name: string) {
  const queryClient = useQueryClient();
  const key = ["settings-report", report];
  const query = useQuery({ queryKey: key, queryFn: () => reportSchedule<T>(report) });
  const draft = useDraft<T>(query.data);
  const [invalid, setInvalid] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  const onValid = (field: string, valid: boolean) => setInvalid((current) => (valid ? current.filter((f) => f !== field) : [...new Set([...current, field])]));
  const discard = () => {
    setInvalid([]);
    draft.discard();
  };
  const save = async () => {
    const before = (query.data ?? {}) as unknown as Record<string, unknown>;
    const after = (draft.draft ?? {}) as unknown as Record<string, unknown>;
    const changes = Object.fromEntries(Object.entries(after).filter(([field, value]) => !BOOKKEEPING.has(field) && JSON.stringify(value) !== JSON.stringify(before[field])));
    setSaving(true);
    try {
      const saved = await setReportSchedule<T>(report, changes as Partial<T>);
      draft.commit(saved);
      queryClient.setQueryData(key, saved);
      toast.success(`${name} saved`);
    } catch (error) {
      toast.error(isApiError(error) ? error.message : `Couldn't save the ${name.toLowerCase()}`);
    } finally {
      setSaving(false);
    }
  };
  return { query, draft: draft.draft, patch: draft.patch, dirty: draft.dirty, discard, save, saving, invalid: invalid.length > 0, onValid };
}
