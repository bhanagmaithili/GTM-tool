-- Local test data for the Research -> Plan flow. Uses the three open [TEST] slots (ids ...c2, c3, c4). Run again to reset them.
--   docker compose -p gtm-new exec -T postgres psql -U beacon -d beacon_crm < scripts/seed/research_plan_demo.sql
-- c2 Case studies : research DONE and approved, ready for Plan.
-- c3 Comparison   : research started (keywords waiting for approval, no questions yet).
-- c4 LinkedIn     : nothing done, start from zero.
DELETE FROM content_research_sets WHERE run_id IN ('00000000-0000-4000-8000-0000000000c2','00000000-0000-4000-8000-0000000000c3');

UPDATE content_sequence_runs SET brief = '{"cta":"Book a demo","angle":null,"notes":null,"reader":null,"proof_text":[],"proof_points":[],"hand_keywords":[],"keyword_source":null,"competitor":null,"competitor_notes":null,
  "case_study":{"customer_context":null,"verified_metrics":[],"implementation_notes":null},
  "topic":"How Acme Corp cut SaaS go-live from 14 to 8 weeks",
  "questions":["How do I write a customer case study?","What is a good time to go live for a SaaS implementation?","How do you measure implementation success?"],
  "web_sources":[
    {"title":"How to write a customer case study","url":"https://example.com/how-to-write-case-study","summary":"Top Google result: structure and examples.","kind":"google","kept":true},
    {"title":"Competitor: implementation case study","url":"https://example.com/competitor-case-study","summary":"A competitor page on the same topic.","kind":"competitor","kept":true},
    {"title":"Off-topic listicle","url":"https://example.com/listicle","summary":"Not relevant.","kind":"google","kept":false}]}'::jsonb
WHERE id = '00000000-0000-4000-8000-0000000000c2';

INSERT INTO content_research_sets (id, run_id, keywords, state, min_impressions, suggested_at, approved_by_id, approved_at, updated_at)
VALUES (gen_random_uuid(), '00000000-0000-4000-8000-0000000000c2',
  '[{"keyword":"saas implementation case study","impressions":0,"clicks":0,"source":"research","intent":"comparison","priority":"high","why":"What the reader searches for."},
    {"keyword":"reduce time to go-live","impressions":0,"clicks":0,"source":"research","intent":"solution","priority":"medium","why":"What the reader wants next."},
    {"keyword":"implementation automation results","impressions":0,"clicks":0,"source":"research","intent":"solution","priority":"low","why":"Proof buyers look for."}]'::jsonb,
  'approved', 100, now(), (SELECT id FROM users WHERE email = 'maithili@beacon.li' LIMIT 1), now(), now());

UPDATE content_sequence_runs SET brief = (coalesce(brief,'{}'::jsonb) - 'questions') || '{"topic":"Why handoff gaps make go-lives late"}'::jsonb
WHERE id = '00000000-0000-4000-8000-0000000000c3';

INSERT INTO content_research_sets (id, run_id, keywords, state, min_impressions, suggested_at, updated_at)
VALUES (gen_random_uuid(), '00000000-0000-4000-8000-0000000000c3',
  '[{"keyword":"implementation handoff gaps","impressions":0,"clicks":0,"source":"research","intent":"problem","priority":"high","why":"Core topic phrase."},
    {"keyword":"sales to implementation handoff","impressions":0,"clicks":0,"source":"research","intent":"problem","priority":"medium","why":"Close variant readers search for."}]'::jsonb,
  'suggested', 100, now(), now());

UPDATE content_sequence_runs SET brief = '{"topic":null}'::jsonb WHERE id = '00000000-0000-4000-8000-0000000000c4';
