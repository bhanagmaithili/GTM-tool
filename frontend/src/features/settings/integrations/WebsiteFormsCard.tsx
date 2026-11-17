import { useQueryClient } from "@tanstack/react-query";
import { Globe, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import {
  getGetWebsiteSetupQueryKey,
  putWebsiteForms,
  putWebsiteSecret,
  useGetWebsiteSetup,
} from "@/shared/api/generated/intake/intake";
import type { WebsiteFormIn } from "@/shared/api/generated/model";
import { isApiError } from "@/shared/api/http";
import { Button, Input, Select, Switch, toast } from "@/shared/ui";
import { SettingRow, SettingsCard } from "../ui/SettingsCard";

const TYPES: [WebsiteFormIn["lead_type"], string][] = [
  ["demo_request", "Demo request"],
  ["contact_sales", "Contact sales"],
  ["content_download", "Content download"],
  ["event", "Event"],
  ["partnership", "Partnership"],
  ["other", "Other"],
];
const blank = (): WebsiteFormIn => ({
  form_key: "",
  label: "",
  lead_type: "demo_request",
  channel: null,
  side: "sales",
  active: true,
});

/** The website forms (admins): the Framer signing secret (write-only), the address to paste into Framer, and which form key is which kind of lead. */
export function WebsiteFormsCard() {
  const queryClient = useQueryClient();
  const query = useGetWebsiteSetup({ query: { retry: false } });
  const view = query.data;
  const unmade = view?.captures_unmade ?? 0;
  const [secret, setSecret] = useState("");
  const [rows, setRows] = useState<WebsiteFormIn[]>([]);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (view) setRows(view.forms.map((row) => ({ ...row })));
  }, [view]);
  if (!view) return null;
  const address = `${window.location.origin}${view.webhook_path}`;
  const dirty = JSON.stringify(rows) !== JSON.stringify(view.forms);
  const keys = rows.map((row) => row.form_key.trim());
  const invalid = rows.some(
    (row, i) =>
      !/^[a-z0-9][a-z0-9_-]{0,79}$/.test(row.form_key) ||
      !row.label.trim() ||
      keys.indexOf(keys[i]) !== i,
  );
  const publish = (next: typeof view) =>
    queryClient.setQueryData(getGetWebsiteSetupQueryKey(), next);
  const failed = (error: unknown) =>
    toast.error(isApiError(error) ? error.message : "That didn't save");
  const edit = (index: number, patch: Partial<WebsiteFormIn>) =>
    setRows((all) =>
      all.map((row, i) =>
        i === index
          ? {
              ...row,
              ...patch,
              ...(patch.lead_type
                ? {
                    side:
                      patch.lead_type === "partnership"
                        ? "partnership"
                        : row.side === "partnership"
                          ? "sales"
                          : row.side,
                  }
                : {}),
            }
          : row,
      ),
    );

  const saveSecret = async () => {
    setSaving(true);
    try {
      publish(await putWebsiteSecret({ secret: secret.trim() }));
      setSecret("");
      toast.success("Signing secret saved");
    } catch (error) {
      failed(error);
    } finally {
      setSaving(false);
    }
  };
  const saveForms = async () => {
    setSaving(true);
    try {
      publish(
        await putWebsiteForms({
          forms: rows.map((row) => ({
            ...row,
            form_key: row.form_key.trim(),
            label: row.label.trim(),
            channel: row.channel?.trim() || null,
          })),
        }),
      );
      toast.success("Saved");
    } catch (error) {
      failed(error);
    } finally {
      setSaving(false);
    }
  };

  return (
    <SettingsCard
      title="Website forms"
      icon={<Globe aria-hidden className="size-4 text-fg-muted" />}
      description="Framer posts each form submission here with a signature. A lead is kept the moment it arrives, whatever happens next. Switch it on under Lead routing > Lead automation."
      save={{
        dirty,
        saving,
        disabled: invalid,
        onSave: () => void saveForms(),
        onDiscard: () => setRows(view.forms.map((row) => ({ ...row }))),
      }}
    >
      {unmade > 0 ? (
        <p
          role="alert"
          className="px-4 py-2.5 text-sm text-warning"
        >{`${unmade} submission${unmade === 1 ? " was" : "s were"} kept but no lead could be made from ${unmade === 1 ? "it" : "them"}. Ask the CRM team to look.`}</p>
      ) : null}
      <SettingRow
        label="Signing secret"
        description={
          view.secret_set
            ? `Set, ends in ····${view.secret_hint ?? ""}. Saving a new one keeps the old one working for 24 hours.`
            : "Not set. Make up a secret of at least 32 characters, put it in the Framer form's webhook settings, and paste the same one here. It is stored sealed and never shown again."
        }
        stacked
      >
        <div className="flex flex-wrap items-center gap-2">
          <Input
            type="password"
            autoComplete="off"
            aria-label="Signing secret"
            placeholder={
              view.secret_set
                ? "Paste a new secret to replace it"
                : "Paste the Framer signing secret"
            }
            value={secret}
            onChange={(event) => setSecret(event.target.value)}
            className="w-full max-w-sm"
          />
          <Button
            size="sm"
            onClick={() => void saveSecret()}
            disabled={saving || secret.trim().length < 16}
          >
            Save secret
          </Button>
        </div>
      </SettingRow>
      <SettingRow
        label="Webhook address"
        description="In Framer, add this address to the form's webhook, ending in the form key from the table below."
        stacked
      >
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 break-all rounded bg-surface-sunken px-2 py-1 font-mono text-xs text-fg">{`${address}<form key>`}</code>
          <Button
            size="xs"
            variant="ghost"
            onClick={() =>
              void navigator.clipboard
                ?.writeText(address)
                .then(() => toast.success("Copied"))
            }
          >
            Copy
          </Button>
        </div>
      </SettingRow>
      <div className="flex flex-col gap-3 px-4 py-3">
        <p className="text-xs font-medium text-fg-muted">
          Forms. A key that isn't listed is still kept, as type Other, with a
          note on the lead.
        </p>
        {rows.map((row, index) => (
          <div
            key={index}
            className="grid grid-cols-1 gap-2 rounded-md border border-line-subtle p-3 sm:grid-cols-[1fr_1.4fr_1fr_1fr_auto_auto_auto] sm:items-center sm:border-0 sm:p-0"
          >
            <Input
              aria-label="Form key"
              placeholder="demo-request"
              value={row.form_key}
              onChange={(event) =>
                edit(index, { form_key: event.target.value.toLowerCase() })
              }
            />
            <Input
              aria-label="Form label"
              placeholder="Website demo request"
              value={row.label}
              onChange={(event) => edit(index, { label: event.target.value })}
            />
            <Select
              aria-label="Lead type"
              value={row.lead_type}
              onChange={(event) =>
                edit(index, {
                  lead_type: event.target.value as WebsiteFormIn["lead_type"],
                })
              }
            >
              {TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
            <Input
              aria-label="Channel"
              placeholder="Channel (optional)"
              value={row.channel ?? ""}
              onChange={(event) => edit(index, { channel: event.target.value })}
            />
            <Select
              aria-label="Side"
              value={row.side}
              disabled={row.lead_type === "partnership"}
              onChange={(event) =>
                edit(index, {
                  side: event.target.value as WebsiteFormIn["side"],
                })
              }
            >
              <option value="sales">Sales</option>
              <option value="partnership">Partnership</option>
            </Select>
            <Switch
              label="Active"
              checked={row.active ?? true}
              onChange={(on) => edit(index, { active: on })}
            />
            <Button
              size="xs"
              variant="ghost"
              aria-label="Remove form"
              className="text-danger"
              onClick={() =>
                setRows((all) => all.filter((_, i) => i !== index))
              }
            >
              <Trash2 />
            </Button>
          </div>
        ))}
        {invalid ? (
          <p className="text-xs text-danger">
            Every form needs a label and a unique key of lower-case letters,
            digits, - or _.
          </p>
        ) : null}
        <div>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setRows((all) => [...all, blank()])}
          >
            <Plus /> Add form
          </Button>
        </div>
      </div>
    </SettingsCard>
  );
}
