import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { companiesApi, contactsApi } from "../../lib/api";
import { getCachedUsers } from "../../lib/cachedFetch";
import type { User } from "../../types";
import { marketingApi } from "../../lib/api/marketing";
import { isChannelComplete, useChannelOptions } from "../../lib/useChannelOptions";
import { useToast } from "../../lib/ToastContext";
import SearchableCompanySelect from "../../components/SearchableCompanySelect";
import MarketingChannelSelect from "../../components/MarketingChannelSelect";
import type { Contact } from "../../types";
import {
  EMPTY_ADD_PROSPECT_FORM,
  type AddProspectFormState,
} from "./types";

type AddProspectModalProps = {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
};

export default function AddProspectModal({
  open,
  onClose,
  onCreated,
}: AddProspectModalProps) {
  const toast = useToast();
  const isMarketing = useLocation().pathname.startsWith("/marketing-inbound");
  const { options: channelOptions } = useChannelOptions();
  const [form, setForm] = useState<AddProspectFormState>(EMPTY_ADD_PROSPECT_FORM);
  const [additionalPhones, setAdditionalPhones] = useState<{ number: string; label?: string }[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  // Marketing Inbound only: optional marketing AE/SDR for this prospect, and whether the
  // picked company is a regular Account Sourcing account (it then becomes a shared account).
  const [teamUsers, setTeamUsers] = useState<User[]>([]);
  const [aeId, setAeId] = useState("");
  const [sdrId, setSdrId] = useState("");
  const [pickedIsRegular, setPickedIsRegular] = useState(false);
  useEffect(() => {
    if (!isMarketing || !open) return;
    getCachedUsers().then((u) => setTeamUsers(u.filter((x) => ["ae", "sdr", "admin", "agency"].includes((x.role || "").toLowerCase())))).catch(() => {});
  }, [isMarketing, open]);
  useEffect(() => {
    if (!isMarketing || !form.company_id) { setPickedIsRegular(false); return; }
    let cancelled = false;
    companiesApi.get(form.company_id).then((c) => { if (!cancelled) setPickedIsRegular(c.lead_origin !== "marketing"); }).catch(() => { if (!cancelled) setPickedIsRegular(false); });
    return () => { cancelled = true; };
  }, [isMarketing, form.company_id]);
  // Marketing Inbound only: the prospect's account isn't in the CRM yet.
  const [newAccount, setNewAccount] = useState(false);
  const [accountName, setAccountName] = useState("");
  const [website, setWebsite] = useState("");

  if (!open) return null;

  // With "Add it now" the account is created together with the prospect, so a
  // picked company isn't needed — the new account's name and website are.
  const submitBlocked = saving || (isMarketing && newAccount ? !accountName.trim() || !website.trim() : !form.company_id);

  const updateField = (field: keyof AddProspectFormState, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
  };

  const updatePhoneRow = (index: number, key: "number" | "label", value: string) => {
    setAdditionalPhones((rows) => rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)));
  };

  const addPhoneRow = () => {
    setAdditionalPhones((rows) => [...rows, { number: "", label: "" }]);
  };

  const removePhoneRow = (index: number) => {
    setAdditionalPhones((rows) => rows.filter((_, i) => i !== index));
  };

  const reset = () => {
    setForm(EMPTY_ADD_PROSPECT_FORM);
    setNewAccount(false);
    setAccountName("");
    setWebsite("");
    setAeId("");
    setSdrId("");
    setAdditionalPhones([]);
    setError("");
    setSaving(false);
  };

  const handleClose = () => {
    if (saving) return;
    reset();
    onClose();
  };

  const handleSubmit = async () => {
    if (isMarketing) {
      if (!form.first_name.trim() || !form.last_name.trim()) {
        setError("First name and last name are required");
        return;
      }
      if (!isChannelComplete(form.marketing_channel, channelOptions)) {
        setError("Choose a channel and its option (for example the event or campaign)");
        return;
      }
    } else if (!form.first_name.trim() && !form.last_name.trim()) {
      setError("First or last name is required");
      return;
    }
    const creatingAccount = isMarketing && newAccount;
    if (creatingAccount) {
      if (!accountName.trim()) { setError("Enter the account name."); return; }
      if (!website.trim() || !website.includes(".")) { setError("Enter the account's website (for example acme.com)."); return; }
    } else if (!form.company_id) {
      setError("Please map this prospect to a company before adding.");
      return;
    }

    setSaving(true);
    setError("");
    try {
      const cleanedAdditionalPhones = additionalPhones
        .map((p) => ({ number: p.number.trim(), label: (p.label || "").trim() }))
        .filter((p) => p.number)
        .map((p) => (p.label ? { number: p.number, label: p.label } : { number: p.number }));
      if (creatingAccount) {
        await marketingApi.addProspectWithAccount({
          account_name: accountName.trim(),
          website: website.trim(),
          marketing_channel: form.marketing_channel.trim() || undefined,
          first_name: form.first_name.trim() || undefined,
          last_name: form.last_name.trim() || undefined,
          email: form.email.trim() || undefined,
          phone: form.phone.trim() || undefined,
          title: form.title.trim() || undefined,
          linkedin_url: form.linkedin_url.trim() || undefined,
          additional_phones: cleanedAdditionalPhones.length ? cleanedAdditionalPhones : undefined,
          additional_notes: form.additional_notes.trim() || undefined,
          assigned_to_id: aeId || undefined,
          sdr_id: sdrId || undefined,
        });
        toast.success(`${accountName.trim()} was added to Marketing Inbound and enrichment has started. The prospect is added to it.`, "Account and prospect created");
        reset();
        onClose();
        onCreated();
        return;
      }
      const created = await contactsApi.create({
        first_name: form.first_name.trim() || undefined,
        last_name: form.last_name.trim() || undefined,
        email: form.email.trim() || undefined,
        phone: form.phone.trim() || undefined,
        title: form.title.trim() || undefined,
        company_id: form.company_id || undefined,
        linkedin_url: form.linkedin_url.trim() || undefined,
        additional_phones: cleanedAdditionalPhones.length ? cleanedAdditionalPhones : undefined,
        ...(isMarketing && form.marketing_channel.trim() ? { marketing_channel: form.marketing_channel.trim() } : {}),
        ...(isMarketing && form.additional_notes.trim() ? { additional_notes: form.additional_notes.trim() } : {}),
        ...(isMarketing && aeId ? { assigned_to_id: aeId } : {}),
        ...(isMarketing && sdrId ? { sdr_id: sdrId } : {}),
      } as Partial<Contact>);
      const displayName = `${form.first_name.trim()} ${form.last_name.trim()}`.trim() || form.email.trim() || "Prospect";
      toast.success(`${displayName} added to ${isMarketing ? "Marketing Inbound" : "Prospecting"}.`, "Prospect created");
      reset();
      onClose();
      onCreated();
      void created;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to create prospect";
      setError(msg);
      toast.error(msg, "Create failed");
      setSaving(false);
    }
  };

  return (
    <>
      <div style={{ position: "fixed", inset: 0, background: "rgba(15, 23, 42, 0.25)", zIndex: 40 }} onClick={handleClose} />
      <div data-mobile-modal style={{ position: "fixed", inset: 0, zIndex: 50, display: "grid", placeItems: "center", padding: 16 }}>
        <div data-mobile-modal-panel style={{ width: "100%", maxWidth: 480, maxHeight: "calc(100vh - 32px)", overflowY: "auto", overscrollBehavior: "contain", borderRadius: 20, background: "#fff", boxShadow: "0 20px 60px rgba(0,0,0,0.15)", padding: 28 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
            <h3 style={{ fontSize: 18, fontWeight: 700, color: "#1d2b3c" }}>Add Prospect</h3>
            <button type="button" onClick={handleClose} style={{ background: "none", border: "none", cursor: saving ? "default" : "pointer", color: "#7f8fa5", fontSize: 18 }}>
              x
            </button>
          </div>
          {error && <div style={{ color: "#dc2626", fontSize: 13, marginBottom: 12, fontWeight: 600 }}>{error}</div>}
          <div style={{ display: "grid", gap: 14 }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>First Name{isMarketing ? <span style={{ color: "#dc2626" }}> *</span> : null}</label>
                <input value={form.first_name} onChange={(e) => updateField("first_name", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="Jane" />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Last Name{isMarketing ? <span style={{ color: "#dc2626" }}> *</span> : null}</label>
                <input value={form.last_name} onChange={(e) => updateField("last_name", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="Smith" />
              </div>
            </div>
            {isMarketing && (
              <div>
                <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Channel <span style={{ color: "#dc2626" }}>*</span></label>
                <MarketingChannelSelect value={form.marketing_channel} onChange={(value) => updateField("marketing_channel", value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13, background: "#fff" }} />
              </div>
            )}
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Email</label>
              <input value={form.email} onChange={(e) => updateField("email", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="jane@company.com" type="email" />
            </div>
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Phone</label>
              <input value={form.phone} onChange={(e) => updateField("phone", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="+1 555 123 4567" />
            </div>
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Additional numbers</label>
              <div style={{ display: "grid", gap: 8 }}>
                {additionalPhones.map((row, index) => (
                  <div key={index} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                    <input
                      value={row.number}
                      onChange={(e) => updatePhoneRow(index, "number", e.target.value)}
                      style={{ flex: "2 1 160px", minWidth: 0, height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }}
                      placeholder="+1 555 987 6543"
                    />
                    <input
                      value={row.label || ""}
                      onChange={(e) => updatePhoneRow(index, "label", e.target.value)}
                      style={{ flex: "1 1 100px", minWidth: 0, height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }}
                      placeholder="mobile / office"
                    />
                    <button
                      type="button"
                      onClick={() => removePhoneRow(index)}
                      aria-label="Remove number"
                      style={{ flex: "0 0 auto", height: 38, width: 38, borderRadius: 10, border: "1px solid #d9e1ec", background: "#f7f9fc", color: "#7f8fa5", display: "inline-flex", alignItems: "center", justifyContent: "center", cursor: "pointer" }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  onClick={addPhoneRow}
                  style={{ alignSelf: "flex-start", border: "1px dashed #bccfe0", background: "#fbfdff", color: "#5e738b", borderRadius: 10, padding: "8px 12px", display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 12, cursor: "pointer" }}
                >
                  <Plus size={14} /> Add number
                </button>
              </div>
            </div>
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Job Title</label>
              <input value={form.title} onChange={(e) => updateField("title", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="VP Engineering" />
            </div>
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Company{isMarketing ? <span style={{ color: "#dc2626" }}> *</span> : null}</label>
              {isMarketing && newAccount ? (
                <div style={{ display: "grid", gap: 10, border: "1px solid #cfe89a", background: "#f6fbea", borderRadius: 12, padding: "12px 14px" }}>
                  <div>
                    <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>New account name <span style={{ color: "#dc2626" }}>*</span></label>
                    <input value={accountName} onChange={(e) => setAccountName(e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13, background: "#fff" }} placeholder="Acme Inc" />
                  </div>
                  <div>
                    <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Website <span style={{ color: "#dc2626" }}>*</span></label>
                    <input value={website} onChange={(e) => setWebsite(e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13, background: "#fff" }} placeholder="acme.com" />
                  </div>
                  <div style={{ fontSize: 12, color: "#4d7c0f" }}>
                    The account is created in Marketing Inbound and enriched automatically, and this prospect is added to it.
                  </div>
                  <button type="button" onClick={() => setNewAccount(false)} style={{ alignSelf: "flex-start", border: 0, background: "transparent", color: "#175089", fontSize: 12, fontWeight: 700, cursor: "pointer", padding: 0 }}>
                    Pick an existing company instead
                  </button>
                </div>
              ) : (
                <>
                  <SearchableCompanySelect
                    value={form.company_id}
                    onChange={(companyId) => updateField("company_id", companyId ?? "")}
                    placeholder="Search company..."
                    allowNone={false}
                  />
                  <div style={{ marginTop: 6, fontSize: 12, color: "#7f8fa5" }}>
                    A prospect must be mapped to an existing company.
                    {isMarketing ? (
                      <>
                        {" "}
                        <button type="button" onClick={() => setNewAccount(true)} style={{ border: 0, background: "transparent", color: "#175089", fontSize: 12, fontWeight: 700, cursor: "pointer", padding: 0 }}>
                          Account not in the CRM? Add it now
                        </button>
                      </>
                    ) : null}
                  </div>
                </>
              )}
            </div>
            {isMarketing && pickedIsRegular && !newAccount && (
              <div style={{ fontSize: 12, lineHeight: 1.5, color: "#3b3a8a", background: "#eef2ff", border: "1px solid #c7d2fe", borderRadius: 10, padding: "8px 12px" }}>
                This account is in Account Sourcing. Only this prospect is added to Marketing Inbound. The account also shows in Marketing Inbound with its own marketing AE and SDR, and keeps its sourcing team.
              </div>
            )}
            {isMarketing && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Marketing AE</label>
                  <select value={aeId} onChange={(e) => setAeId(e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 10px", fontSize: 13, background: "#fff" }}>
                    <option value="">Account default</option>
                    {teamUsers.map((u) => <option key={u.id} value={u.id}>{u.name || u.email}</option>)}
                  </select>
                </div>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Marketing SDR</label>
                  <select value={sdrId} onChange={(e) => setSdrId(e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 10px", fontSize: 13, background: "#fff" }}>
                    <option value="">Account default</option>
                    {teamUsers.map((u) => <option key={u.id} value={u.id}>{u.name || u.email}</option>)}
                  </select>
                </div>
              </div>
            )}
            <div>
              <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>LinkedIn URL</label>
              <input value={form.linkedin_url} onChange={(e) => updateField("linkedin_url", e.target.value)} style={{ width: "100%", height: 38, border: "1px solid #d9e1ec", borderRadius: 10, padding: "0 12px", fontSize: 13 }} placeholder="https://linkedin.com/in/..." />
            </div>
            {isMarketing && (
              <div>
                <label style={{ fontSize: 12, fontWeight: 700, color: "#5e738b", marginBottom: 6, display: "block" }}>Additional Notes</label>
                <textarea
                  value={form.additional_notes}
                  onChange={(e) => updateField("additional_notes", e.target.value)}
                  rows={3}
                  placeholder="Anything useful about this person — where you met, what they asked about, context for the SDR…"
                  style={{ width: "100%", boxSizing: "border-box", border: "1px solid #d9e1ec", borderRadius: 10, padding: "9px 12px", fontSize: 13, lineHeight: 1.5, resize: "vertical", fontFamily: "inherit" }}
                />
                <div style={{ marginTop: 6, fontSize: 12, color: "#7f8fa5" }}>
                  Saved as the first note on the prospect&apos;s page and shown in the Comments column of the table.
                </div>
              </div>
            )}
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 20 }}>
            <button type="button" onClick={handleClose} disabled={saving} style={{ height: 38, padding: "0 16px", borderRadius: 10, border: "1px solid #d9e1ec", background: "#fff", color: "#5e738b", fontSize: 13, fontWeight: 700, cursor: saving ? "default" : "pointer" }}>Cancel</button>
            <button type="button" disabled={submitBlocked} onClick={() => void handleSubmit()} style={{ height: 38, padding: "0 16px", borderRadius: 10, border: "none", background: submitBlocked ? "#9eb6d2" : "#175089", color: "#fff", fontSize: 13, fontWeight: 700, cursor: submitBlocked ? "default" : "pointer" }}>
              {saving ? "Creating..." : "Add Prospect"}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
