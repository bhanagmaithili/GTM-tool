import type { Schedule } from "@/shared/api/legacyReports";
import { formatRelative } from "@/shared/lib/format";
import { Switch } from "@/shared/ui";
import { EmailListField, TimeOfDay, TimezoneSelect, WeekdayPicker } from "../ui/fields";
import { SettingRow } from "../ui/SettingsCard";

interface Props<T extends Schedule> {
  s: T;
  patch: (changes: Partial<T>) => void;
  disabled: boolean;
}

/** On or off, which days, and at what time. */
export function TimingRows<T extends Schedule>({ s, patch, disabled, what }: Props<T> & { what: string }) {
  return (
    <>
      <SettingRow
        label="Send automatically"
        description={
          !s.enabled
            ? `Off: the ${what} only goes out when someone sends it from here.`
            : s.last_scheduled_send_at
              ? `Last sent on schedule ${formatRelative(s.last_scheduled_send_at)}.`
              : `Goes out on the days and at the time below.`
        }
      >
        <Switch checked={s.enabled} disabled={disabled} label={`Send the ${what} automatically`} onChange={(enabled) => patch({ enabled } as Partial<T>)} />
      </SettingRow>
      <SettingRow label="Send on">
        <WeekdayPicker label={`Days the ${what} goes out`} value={s.send_days} disabled={disabled || !s.enabled} onChange={(send_days) => patch({ send_days } as Partial<T>)} />
      </SettingRow>
      <SettingRow label="Send at">
        <span className="flex flex-wrap items-center gap-2">
          <TimeOfDay
            label={`Time the ${what} goes out`}
            hour={s.send_hour}
            minute={s.send_minute}
            disabled={disabled || !s.enabled}
            onChange={(send_hour, send_minute) => patch({ send_hour, send_minute } as Partial<T>)}
          />
          <TimezoneSelect
            label={`Time zone the ${what} is sent in`}
            value={s.send_timezone}
            disabled={disabled || !s.enabled}
            onChange={(send_timezone) => patch({ send_timezone } as Partial<T>)}
          />
        </span>
      </SettingRow>
    </>
  );
}

/** Who gets it, and what happens outside production. `onValid` says whether every address can be saved. */
export function DeliveryRows<T extends Schedule>({ s, patch, disabled, onValid }: Props<T> & { onValid: (field: "recipients" | "nonprod_recipients", valid: boolean) => void }) {
  return (
    <>
      <SettingRow stacked label="Recipients" description="Everyone here gets the same report. Leave it empty to go back to the built-in list.">
        <EmailListField
          label="Recipients"
          value={s.recipients}
          disabled={disabled}
          onChange={(recipients, valid) => {
            patch({ recipients } as Partial<T>);
            onValid("recipients", valid);
          }}
        />
      </SettingRow>
      <SettingRow
        label="Send on schedule outside production"
        description="Staging and local copies never email the list above; with this on, they send on schedule to the test addresses below."
      >
        <Switch
          checked={s.nonprod_scheduled_enabled}
          disabled={disabled}
          label="Send on schedule outside production"
          onChange={(nonprod_scheduled_enabled) => patch({ nonprod_scheduled_enabled } as Partial<T>)}
        />
      </SettingRow>
      <SettingRow
        stacked
        label="Test addresses"
        description="Outside production, only these can receive this report, scheduled or sent by hand. A server setting can replace this list."
      >
        <EmailListField
          label="Test addresses"
          value={s.nonprod_recipients}
          disabled={disabled}
          onChange={(nonprod_recipients, valid) => {
            patch({ nonprod_recipients } as Partial<T>);
            onValid("nonprod_recipients", valid);
          }}
        />
      </SettingRow>
    </>
  );
}
