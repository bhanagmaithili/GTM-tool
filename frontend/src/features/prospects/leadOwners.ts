export interface LeadOwners {
  ae: string;
  sdr: string;
}

export const NO_OWNERS: LeadOwners = { ae: "", sdr: "" };

/** The owners a marketing lead is sent with; a blank slot takes the account's marketing AE or SDR. */
export function ownerIds(owners: LeadOwners): { assigned_to_id?: string; sdr_id?: string } {
  return { ...(owners.ae ? { assigned_to_id: owners.ae } : {}), ...(owners.sdr ? { sdr_id: owners.sdr } : {}) };
}
