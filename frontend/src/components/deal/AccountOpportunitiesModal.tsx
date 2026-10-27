import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, BriefcaseBusiness, Loader2, X } from "lucide-react";
import { dealsApi } from "../../lib/api";
import { getCachedUsers } from "../../lib/cachedFetch";
import { formatCurrencyAmount } from "../../lib/currencies";
import { formatDateOnly } from "../../lib/utils";
import type { Company, Deal, DealStageSetting, User } from "../../types";
import "./account-opportunities.css";

interface Props {
  company: Company;
  stages: DealStageSetting[];
  onClose: () => void;
}

export default function AccountOpportunitiesModal({ company, stages, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const requestRef = useRef(0);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const load = useCallback(async () => {
    const requestId = ++requestRef.current;
    setLoading(true);
    setError("");
    try {
      // Read every page for this account, including closed opportunities.
      const [rows, team] = await Promise.all([dealsApi.listAll(company.id), getCachedUsers()]);
      if (requestRef.current === requestId) {
        setDeals(rows);
        setUsers(team);
      }
    } catch (err) {
      if (requestRef.current === requestId) {
        setError(err instanceof Error ? err.message : "Could not load opportunities. Please try again.");
      }
    } finally {
      if (requestRef.current === requestId) setLoading(false);
    }
  }, [company.id]);

  useEffect(() => {
    void load();
    return () => { requestRef.current++; };
  }, [load]);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  // The deal opens on its own page (the rebuilt deal record).
  const openDeal = (dealId: string) => {
    onClose();
    navigate(`/deals/${dealId}`);
  };

  // The paginated list includes assignment IDs but does not join user names.
  const assigneeName = (id?: string | null, name?: string | null) =>
    name || users.find((user) => user.id === id)?.name || (id ? "Assigned user unavailable" : "Unassigned");

  return (
    <dialog
      ref={dialogRef}
      className="account-opportunities-dialog"
      aria-labelledby="account-opportunities-title"
      onCancel={onClose}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <div className="account-opportunities-header">
        <div>
          <h2 id="account-opportunities-title"><BriefcaseBusiness size={20} /> Opportunities{!loading && !error ? ` (${deals.length})` : ""}</h2>
          <p>{company.name}</p>
        </div>
        <button type="button" className="account-opportunities-close" aria-label="Close opportunities" onClick={onClose}><X size={20} /></button>
      </div>
      <div className="account-opportunities-body">
        {error && (
          <div role="alert" className="account-opportunities-error">
            <p>{error}</p>
            <button type="button" className="account-opportunity-open" disabled={loading} onClick={() => { void load(); }}>Try again</button>
          </div>
        )}
        {loading ? (
          <div role="status" className="account-opportunities-empty"><Loader2 size={20} className="animate-spin" /> Loading opportunities…</div>
        ) : !error && deals.length === 0 ? (
          <div className="account-opportunities-empty"><BriefcaseBusiness size={28} /><strong>No opportunities yet</strong><span>Deals linked to this account will appear here. Use Add to Deal on the account page to create one.</span></div>
        ) : (
          <div className="account-opportunities-list">
            {deals.map((deal) => (
              <article key={deal.id} className="account-opportunity-card">
                <div className="account-opportunity-heading">
                  <h3>{deal.name}</h3>
                  <span className="account-opportunity-stage">{stages.find((stage) => stage.id === deal.stage)?.label ?? deal.stage.replace(/_/g, " ")}</span>
                </div>
                <dl className="account-opportunity-fields">
                  <div><dt>Value</dt><dd>{formatCurrencyAmount(deal.value, deal.currency_code)}</dd></div>
                  <div><dt>Owner</dt><dd>{assigneeName(deal.assigned_to_id, deal.assigned_rep_name)}</dd></div>
                  <div><dt>SDR</dt><dd>{assigneeName(deal.sdr_id, deal.sdr_name)}</dd></div>
                  <div><dt>Close date</dt><dd>{formatDateOnly(deal.close_date || deal.close_date_est)}</dd></div>
                </dl>
                {deal.next_step && <p className="account-opportunity-next-step"><strong>Next step:</strong> {deal.next_step}</p>}
                <button type="button" className="account-opportunity-open" onClick={() => openDeal(deal.id)}>
                  <ArrowRight size={15} />
                  View full deal
                  <span className="sr-only">: {deal.name}</span>
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </dialog>
  );
}
