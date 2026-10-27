# Data providers to pair with Apollo

Prices were checked on each vendor's own pricing page on 2026-10-26: USD, monthly billing, entry plan. Quality figures come from ColdIQ's benchmark (400 contacts for email, 53 for mobile). ColdIQ runs a data marketplace, so treat those figures as a rough guide; no independent 2026 test was found. The CRM calls providers from its backend, so the table records whether the entry plan includes API access.

| Need | Pick | Entry price | API on entry plan | Why | Watch out for |
|---|---|---|---|---|---|
| Work email, mobile, company record | **Prospeo** | $49/user/mo for 2,000 credits (~$0.025 per email, ~$0.25 per mobile) | Yes | One API covers people search, email, mobile and firmographics. Best mobile coverage in the test (93% EU, 98% US). Misses are free and credits roll over. | Priced per user. Search API rate limit is tight on Starter. Check the terms before one seat serves the whole team. |
| Cheaper US mobiles (alternative) | LeadMagic | $99/mo for 5,000 credits (~$0.10 per mobile) | Yes | Cheapest mobiles; also tech stack, funding and job-change data | Weak EU mobile coverage (14%). One seat. |
| Retry the misses | **FullEnrich** | $29/mo for 500 credits | Yes | Queries 25+ providers in turn. Best email find rate in the test. | Slow (around 2 minutes per mobile), so call it asynchronously |
| Verify emails before Instantly sends | **MillionVerifier** | $89 one-off for 50,000 checks (~$0.002 each) | Yes | Credits never expire; catch-all checks included | No independent accuracy study found |
| Buying signals | **PredictLeads** | $0.04 per credit, $40/mo minimum; 100 free credits a month | Yes, plus webhooks | Hiring, technology, news and funding in one feed | No rollover; watching a company costs 1 credit a month |
| Website visitor identification (optional) | Snitcher | $49/mo for 50 identified companies | REST API and webhooks | Shows which companies visit beacon.li | Relies on GDPR "legitimate interest" |
| Tech stack from job posts | TheirStack | $49/mo for 1,500 API credits | Separate API plan | "Who is hiring for X" lists of new accounts | Free tier size not published |

**Free sources worth wiring in:**
- UK Companies House API: free key, 600 requests per 5 minutes.
- SEC EDGAR: Form D filings show US private fundraises. Requests must send a User-Agent naming the company and an email address.
- Greenhouse, Lever and Ashby public job-board APIs.
- The open-source wappalyzergo library, to detect tech stacks from company websites.

**Starter stack:** Prospeo, FullEnrich, MillionVerifier and PredictLeads cost about **$87–127 a month**, or $136–176 with Snitcher.
- Integrate in this order: Prospeo, then MillionVerifier, then PredictLeads.
- Add FullEnrich once miss rates have been measured.
- Move to annual plans only after 2–3 months of real usage, because annual credits are granted up front and reset each year.

**Avoid:**
- Proxycurl: shut down in July 2025 after LinkedIn sued it.
- Kaspr: fined €240k by France's privacy regulator (CNIL) for scraping LinkedIn contact details.
- ProAPIs: being sued by LinkedIn.
- Clay: API access only on plans of about $450/month or more.
- Not cheap: ZoomInfo, Cognism, 6sense, Bombora, Common Room ($2.5k/mo), BuiltWith ($295/mo), Wappalyzer ($250/mo).

**Could not verify:**
- NeverBounce and Crunchbase blocked automated access to their pricing pages.
- People Data Labs and Clay pricing pages contradict themselves.

Sources: each vendor's /pricing page; coldiq.com/benchmarks; cnil.fr (Kaspr fine); nubela.co/blog/goodbye-proxycurl; Companies House and SEC developer docs.
