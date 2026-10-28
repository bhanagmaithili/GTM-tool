"""Labels for the opportunity and MEDDPICC columns the classic Opportunity Details panel kept on ``companies``.

The panel is gone (no account had any of it filled in; each deal keeps its own MEDDPICC in gtm/modules/deals),
and the columns stay in the database. These labels remain so an account's History still names old changes.
"""
from __future__ import annotations

FIELDS: tuple[tuple[str, str], ...] = (
    ("opp_name", "Opportunity name"),
    ("opp_stage", "Stage"),
    ("opp_current_deal_status", "Current deal status"),
    ("opp_amount", "Amount ($)"),
    ("opp_arr", "ARR ($)"),
    ("opp_multiyear_license_fee", "Multi-year licence fee ($)"),
    ("opp_service_fee", "Service fee ($)"),
    ("opp_close_date", "Close date"),
    ("opp_forecast_category", "Forecast category"),
    ("opp_probability", "Probability (%)"),
    ("opp_owner", "Opportunity owner"),
    ("opp_solution_engineer", "Solution engineer"),
    ("opp_type", "Type"),
    ("opp_sales_category", "Sales category"),
    ("opp_geolocation", "Geolocation"),
    ("opp_poc_start_date", "POC start date"),
    ("opp_poc_status", "POC status"),
    ("opp_aop_doc_link", "AOP doc link"),
    ("opp_msp_doc_link", "MSP doc link"),
    ("medd_metrics", "Metrics"),
    ("medd_economic_buyer", "Economic buyer"),
    ("medd_eb_top_2_priorities", "Economic buyer's top 2 priorities"),
    ("medd_decision_criteria", "Decision criteria"),
    ("medd_decision_process", "Decision process"),
    ("medd_paper_process", "Paper process"),
    ("medd_business_initiatives", "Business initiatives"),
    ("medd_business_pains", "Business pains"),
    ("medd_size_business_pain", "Size of business pain ($)"),
    ("medd_who_impacted_business", "Who is impacted (business)"),
    ("medd_technical_pains", "Technical pains"),
    ("medd_size_technical_pain", "Size of technical pain ($)"),
    ("medd_who_impacted_technical", "Who is impacted (technical)"),
    ("medd_champion", "Champion"),
    ("medd_champion_win", "Champion's win"),
    ("medd_competition", "Competition"),
)
LABELS = dict(FIELDS)
