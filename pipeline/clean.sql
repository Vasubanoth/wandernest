-- =====================================================================
-- WanderNest cleaning pipeline (DuckDB SQL)
-- Runs on every dashboard refresh against the RAW tables:
--   raw_ads, raw_leads, raw_bookings  (every column loaded as text, plus src_row = sheet row number)
-- Parameter: {fx_usd_inr}  (USD -> INR rate for USD-billed ad accounts)
-- Nothing here edits the source; the source sheet stays raw and auditable.
-- =====================================================================

-- ---------- 0. Reference / mapping tables --------------------------------
CREATE OR REPLACE TABLE map_platform AS SELECT * FROM (VALUES
  ('meta','Meta'),('facebook','Meta'),('facebook ads','Meta'),('fb','Meta'),('instagram','Meta'),
  ('google','Google'),('google ads','Google'),('adwords','Google'),
  ('organic','Organic'),('referral','Referral'),('affiliate','Affiliate'),('direct','Direct')
) t(raw, clean);

CREATE OR REPLACE TABLE map_dest AS SELECT * FROM (VALUES
  ('japan','Japan'),('europe','Europe'),('europe tours','Europe'),('bali','Bali'),('indonesia - bali','Bali'),
  ('dubai','Dubai'),('uae','Dubai'),('thailand','Thailand'),('maldives','Maldives'),('vietnam','Vietnam'),
  ('singapore','Singapore'),('ladakh','Ladakh'),('kerala','Kerala'),('kashmir','Kashmir'),('srinagar','Kashmir'),
  ('rajasthan','Rajasthan'),('brand','Brand (all destinations)')
) t(raw, clean);

CREATE OR REPLACE TABLE map_city AS SELECT * FROM (VALUES
  ('mumbai','Mumbai'),('bombay','Mumbai'),('delhi','Delhi'),('new delhi','Delhi'),('delhi ncr','Delhi'),
  ('bengaluru','Bengaluru'),('bangalore','Bengaluru'),('blr','Bengaluru'),('chennai','Chennai'),('madras','Chennai'),
  ('kolkata','Kolkata'),('calcutta','Kolkata'),('gurugram','Gurugram'),('gurgaon','Gurugram'),('kochi','Kochi'),
  ('cochin','Kochi'),('vizag','Visakhapatnam'),('visakhapatnam','Visakhapatnam'),('hyderabad','Hyderabad'),
  ('pune','Pune'),('ahmedabad','Ahmedabad'),('noida','Noida'),('lucknow','Lucknow'),('jaipur','Jaipur'),
  ('chandigarh','Chandigarh'),('indore','Indore'),('patna','Patna'),('nagpur','Nagpur'),('coimbatore','Coimbatore'),
  ('surat','Surat'),('bhopal','Bhopal'),('other','Other')
) t(raw, clean);

-- fallback formatter for values not in a lookup table (new rows typed into the sheet still get a tidy label)
CREATE OR REPLACE MACRO initcap(s) AS CASE WHEN s IS NULL OR s = '' THEN NULL ELSE upper(s[1]) || lower(s[2:]) END;

-- ---------- 1. AD SPEND --------------------------------------------------
CREATE OR REPLACE VIEW ads_typed AS
SELECT
  r.src_row,
  CAST(coalesce(try_strptime(trim(r.date), '%Y-%m-%d'), try_strptime(trim(r.date), '%d/%m/%Y')) AS DATE) AS date,
  trim(r.platform)                                    AS platform_raw,
  coalesce(mp.clean, trim(r.platform))                AS platform,
  r.campaign                                          AS campaign_raw,
  trim(r.campaign)                                    AS campaign,
  trim(r.ad_set)                                      AS ad_set,
  r.spend                                             AS spend_text,
  try_cast(regexp_replace(r.spend, '[^0-9.\-]', '', 'g') AS DOUBLE) AS spend_num,
  upper(trim(coalesce(r.currency, 'INR')))            AS currency,
  try_cast(regexp_replace(r.impressions, '[^0-9\-]', '', 'g') AS BIGINT) AS impressions_raw,
  try_cast(regexp_replace(r.clicks, '[^0-9\-]', '', 'g') AS BIGINT)      AS clicks,
  try_cast(regexp_replace(r.platform_leads, '[^0-9\-]', '', 'g') AS BIGINT) AS platform_leads
FROM raw_ads r
LEFT JOIN map_platform mp ON lower(trim(r.platform)) = mp.raw;

CREATE OR REPLACE TABLE ads_clean AS
SELECT
  date, platform, campaign, ad_set,
  spend_num * CASE WHEN currency = 'USD' THEN {fx_usd_inr} ELSE 1 END AS spend_inr,
  currency,
  abs(impressions_raw) AS impressions,          -- sign-flipped exports; clicks/CTR confirm magnitude is right
  clicks, platform_leads,
  src_row
FROM ads_typed
WHERE date IS NOT NULL AND campaign <> ''
QUALIFY row_number() OVER (PARTITION BY date, platform, campaign, ad_set ORDER BY src_row) = 1;  -- re-exported days

-- campaign / ad set dimension, derived from the spend file itself (so new campaigns flow through automatically)
CREATE OR REPLACE TABLE dim_adset AS
SELECT DISTINCT campaign, ad_set,
  any_value(platform) OVER (PARTITION BY campaign) AS platform
FROM ads_clean;

CREATE OR REPLACE TABLE dim_campaign AS
SELECT campaign, any_value(platform) AS platform,
  coalesce(md.clean, initcap(split_part(campaign, '_', 2))) AS campaign_dest,
  CASE
    WHEN campaign ILIKE 'GGL_brand%'          THEN 'Google brand search'
    WHEN campaign ILIKE '%pmax%'              THEN 'Google PMax'
    WHEN campaign ILIKE 'GGL_%search%'        THEN 'Google search'
    WHEN campaign ILIKE '%retarget%'          THEN 'Meta retargeting'
    WHEN campaign ILIKE '%leadform%'          THEN 'Meta instant form'
    WHEN campaign ILIKE '%static_offer%'      THEN 'Meta static offer'
    WHEN campaign ILIKE '%video%'             THEN 'Meta video (prospecting)'
    ELSE 'Other' END AS campaign_type
FROM (SELECT DISTINCT campaign, platform FROM ads_clean) c
LEFT JOIN map_dest md ON md.raw = lower(split_part(campaign, '_', 2))
GROUP BY ALL;

-- ad set -> campaign lookup, only where the ad set name is unique to one campaign
CREATE OR REPLACE TABLE map_adset_campaign AS
SELECT ad_set, any_value(campaign) AS campaign
FROM dim_adset GROUP BY ad_set HAVING count(DISTINCT campaign) = 1;

-- ---------- 2. LEADS ----------------------------------------------------
CREATE OR REPLACE VIEW leads_typed AS
SELECT
  r.src_row,
  trim(r.lead_id) AS lead_id,
  r.created_at    AS created_at_raw,
  CASE
    WHEN trim(r.created_at) LIKE '%Z'                         -- UTC -> IST (+5:30)
      THEN coalesce(try_strptime(trim(r.created_at), '%Y-%m-%dT%H:%M:%SZ'),
                    try_strptime(trim(r.created_at), '%Y-%m-%dT%H:%MZ')) + INTERVAL 330 MINUTE
    WHEN r.created_at LIKE '%/%'                              -- DD/MM/YYYY (day > 12 occurs, month never does)
      THEN coalesce(try_strptime(trim(r.created_at), '%d/%m/%Y %I:%M %p'),
                    try_strptime(trim(r.created_at), '%d/%m/%Y %H:%M'),
                    try_strptime(trim(r.created_at), '%d/%m/%Y'))
    ELSE coalesce(try_strptime(trim(r.created_at), '%Y-%m-%d %H:%M'),
                  try_strptime(trim(r.created_at), '%Y-%m-%d %H:%M:%S'),
                  try_strptime(trim(r.created_at), '%Y-%m-%dT%H:%M:%S'),
                  try_strptime(trim(r.created_at), '%Y-%m-%d'))
  END AS created_at,
  trim(r.platform) AS platform_raw,
  coalesce(mp.clean, initcap(trim(r.platform))) AS platform,
  nullif(nullif(trim(r.utm_campaign), ''), '(not set)') AS utm_campaign,
  nullif(nullif(trim(r.utm_adset), ''), '(not set)')    AS utm_adset,
  trim(r.lead_destination) AS lead_destination_raw,
  coalesce(md.clean, initcap(trim(r.lead_destination)), 'Unknown') AS lead_destination,
  trim(r.city) AS city_raw,
  CASE WHEN nullif(trim(r.city), '') IS NULL THEN 'Unknown'
       ELSE coalesce(mc.clean, initcap(trim(r.city))) END AS city,
  coalesce(nullif(trim(r.age_band), ''), 'Unknown') AS age_band,
  lower(trim(r.device)) AS device,
  lower(replace(trim(r.stage), ' ', '_')) AS stage,
  trim(r.phone_hash) AS phone_hash
FROM raw_leads r
LEFT JOIN map_platform mp ON lower(trim(r.platform)) = mp.raw
LEFT JOIN map_dest md     ON lower(trim(r.lead_destination)) = md.raw
LEFT JOIN map_city mc     ON lower(trim(r.city)) = mc.raw;

CREATE OR REPLACE TABLE leads_dedup AS
SELECT * FROM leads_typed
WHERE lead_id <> ''
QUALIFY row_number() OVER (PARTITION BY lead_id ORDER BY src_row) = 1;   -- same lead exported twice in two date formats

CREATE OR REPLACE TABLE leads_clean AS
WITH resolved AS (
  SELECT l.*,
    -- campaign: keep the UTM if it is a real campaign; else recover it from the ad set (each ad set lives in one campaign)
    CASE WHEN dc.campaign IS NOT NULL THEN l.utm_campaign
         WHEN mac.campaign IS NOT NULL THEN mac.campaign
         ELSE l.utm_campaign END AS campaign,
    CASE WHEN dc.campaign IS NOT NULL THEN 'ok'
         WHEN l.utm_campaign IS NULL AND mac.campaign IS NOT NULL THEN 'campaign recovered from ad set'
         WHEN l.utm_campaign IS NOT NULL AND mac.campaign IS NOT NULL THEN 'renamed campaign mapped via ad set'
         WHEN l.platform IN ('Meta','Google') THEN 'paid lead, unattributable'
         ELSE 'not paid' END AS attribution_note,
    l.utm_adset AS ad_set,
    lag(l.created_at) OVER (PARTITION BY l.phone_hash ORDER BY l.created_at, l.src_row) AS prev_same_phone_at
  FROM leads_dedup l
  LEFT JOIN dim_campaign dc        ON dc.campaign = l.utm_campaign
  LEFT JOIN map_adset_campaign mac ON mac.ad_set = l.utm_adset
)
SELECT r.*,
  (r.city_raw ILIKE 'test' OR r.lead_id ILIKE 'WNTE%') AS is_test,
  (r.prev_same_phone_at IS NOT NULL
     AND r.created_at - r.prev_same_phone_at <= INTERVAL 24 HOUR) AS is_resubmit,
  r.platform IN ('Meta','Google') AS is_paid,
  CAST(r.created_at AS DATE) AS lead_date,
  coalesce(dc.campaign_dest, r.lead_destination) AS campaign_dest,
  dc.campaign_type
FROM resolved r
LEFT JOIN dim_campaign dc ON dc.campaign = r.campaign;

-- ---------- 3. BOOKINGS ---------------------------------------------------
CREATE OR REPLACE VIEW bookings_typed AS
SELECT
  r.src_row,
  trim(r.booking_id) AS booking_id,
  trim(r.lead_id)    AS lead_id,
  coalesce(try_strptime(trim(r.booking_datetime), '%Y-%m-%d %H:%M:%S'),
           try_strptime(trim(r.booking_datetime), '%Y-%m-%d %H:%M'),
           try_strptime(trim(r.booking_datetime), '%d/%m/%Y %H:%M'),
           try_strptime(trim(r.booking_datetime), '%Y-%m-%d')) AS booking_at_raw,
  coalesce(md.clean, initcap(trim(r.destination)), 'Unknown') AS destination,
  trim(r.destination) AS destination_raw,
  try_cast(regexp_replace(r.travellers, '[^0-9]', '', 'g') AS INTEGER)            AS travellers,
  try_cast(regexp_replace(r.gross_revenue_inr, '[^0-9.\-]', '', 'g') AS DOUBLE)   AS gross_raw,
  try_cast(regexp_replace(r.margin_inr, '[^0-9.\-]', '', 'g') AS DOUBLE)          AS margin_raw,
  lower(trim(r.status))       AS status,
  lower(trim(r.product_type)) AS product_type
FROM raw_bookings r
LEFT JOIN map_dest md ON lower(trim(r.destination)) = md.raw;

CREATE OR REPLACE TABLE bookings_clean AS
WITH d AS (
  SELECT * FROM bookings_typed WHERE booking_id <> ''
  QUALIFY row_number() OVER (PARTITION BY booking_id ORDER BY src_row) = 1   -- exact duplicate rows
), j AS (
  SELECT d.*, l.created_at AS lead_created_at, (l.lead_id IS NOT NULL) AS lead_found
  FROM d LEFT JOIN leads_clean l USING (lead_id)
), fixed AS (
  SELECT j.*,
    -- revenue keyed in paise / with extra zeros: > ₹5 lakh per traveller is impossible for these packages (max real ≈ ₹2.2 lakh)
    (gross_raw / nullif(travellers, 0) > 500000) AS revenue_inflated,
    CASE WHEN gross_raw / nullif(travellers, 0) > 500000 THEN gross_raw / 100 ELSE gross_raw END AS gross_revenue_inr,
    -- booking stamped a year early (2025 instead of 2026): before its own lead was created
    (lead_created_at IS NOT NULL AND booking_at_raw < lead_created_at) AS date_before_lead,
    CASE WHEN lead_created_at IS NOT NULL AND booking_at_raw < lead_created_at
         THEN greatest(booking_at_raw + INTERVAL 1 YEAR, lead_created_at)
         ELSE booking_at_raw END AS booking_at
  FROM j
)
SELECT *,
  status = 'confirmed' AS is_confirmed,
  -- cancelled / refunded rows carry the reversal of a margin that was never booked; net margin = 0 for them
  CASE WHEN status = 'confirmed' THEN margin_raw ELSE 0 END AS net_margin_inr,
  CASE WHEN status = 'confirmed' THEN gross_revenue_inr ELSE 0 END AS net_revenue_inr,
  CASE WHEN status <> 'confirmed' THEN abs(margin_raw) ELSE 0 END AS margin_lost_to_cancellation
FROM fixed;

-- ---------- 4. BOOKING-LAG MATURITY CURVES (per destination) -------------
-- Share of a cohort's eventual bookings that arrive within N days of the lead, learned from cohorts that are
-- at least 150 days old. Long-haul (Japan / Europe / Maldives) book ~2x slower than the rest, so one curve
-- per destination; 'ALL' is the fallback for destinations with too little history.
CREATE OR REPLACE TABLE lag_curve AS
WITH cut AS (SELECT max(booking_at) AS data_cutoff FROM bookings_clean),
mature AS (
  SELECT l.lead_destination AS dest,
         least(400, greatest(0, date_diff('day', l.created_at, b.booking_at))) AS lag_days
  FROM leads_clean l JOIN bookings_clean b USING (lead_id) CROSS JOIN cut
  WHERE NOT l.is_test AND l.created_at <= cut.data_cutoff - INTERVAL 150 DAY
), m2 AS (SELECT dest, lag_days FROM mature UNION ALL SELECT 'ALL', lag_days FROM mature),
ok AS (SELECT dest FROM m2 GROUP BY dest HAVING count(*) >= 100),
hist AS (SELECT dest, lag_days, count(*) n FROM m2 WHERE dest IN (SELECT dest FROM ok) GROUP BY ALL),
grid AS (SELECT dest, range AS d FROM ok CROSS JOIN range(0, 401))
SELECT g.dest, g.d AS days_since_lead,
  sum(coalesce(h.n, 0)) OVER (PARTITION BY g.dest ORDER BY g.d) * 1.0
    / sum(coalesce(h.n, 0)) OVER (PARTITION BY g.dest) AS share_booked
FROM grid g LEFT JOIN hist h ON h.dest = g.dest AND h.lag_days = g.d;

-- ---------- 5. LEAD-LEVEL FACT (lead + its booking) ---------------------
CREATE OR REPLACE TABLE fact_lead AS
WITH cut AS (SELECT max(booking_at) AS data_cutoff FROM bookings_clean)
SELECT
  l.lead_id, l.lead_date, l.created_at, l.platform, l.campaign, l.ad_set, l.campaign_type, l.campaign_dest,
  l.lead_destination, l.city, l.age_band, l.device, l.stage, l.is_paid, l.attribution_note,
  (b.booking_id IS NOT NULL) AS has_booking,
  coalesce(b.is_confirmed, FALSE) AS booked,                  -- confirmed booking
  coalesce(b.is_confirmed AND b.product_type = 'package', FALSE) AS booked_package,
  coalesce(b.status IN ('cancelled','refunded'), FALSE) AS cancelled,
  coalesce(b.net_margin_inr, 0)  AS margin_inr,
  coalesce(b.net_revenue_inr, 0) AS revenue_inr,
  coalesce(b.margin_lost_to_cancellation, 0) AS margin_lost,
  b.product_type, b.booking_at,
  date_diff('day', l.created_at, b.booking_at) AS lag_days,
  -- funnel flags: a booking implies the lead was connected and quoted even if the CRM stage is stale
  (l.stage IN ('connected','quoted') OR b.booking_id IS NOT NULL) AS reached_connected,
  (l.stage = 'quoted' OR b.booking_id IS NOT NULL)                AS reached_quoted,
  l.stage IN ('junk','duplicate')                                 AS junk_or_dup,
  l.stage = 'not_reachable'                                       AS unreachable,
  -- share of this lead's eventual booking chance that has had time to arrive by the data cut-off
  coalesce(lc.share_booked, lca.share_booked, 1.0)                AS exp_share
FROM leads_clean l
CROSS JOIN cut
LEFT JOIN bookings_clean b USING (lead_id)
LEFT JOIN lag_curve lc  ON lc.dest = l.lead_destination
                       AND lc.days_since_lead = least(400, greatest(0, date_diff('day', l.created_at, cut.data_cutoff)))
LEFT JOIN lag_curve lca ON lca.dest = 'ALL'
                       AND lca.days_since_lead = least(400, greatest(0, date_diff('day', l.created_at, cut.data_cutoff)))
WHERE NOT l.is_test AND NOT l.is_resubmit;

-- ---------- 6. DAILY PERFORMANCE MART (spend joined to leads & margin) ---
-- Margin is attributed to the day the LEAD arrived (cohort view), so spend and the margin it bought line up.
CREATE OR REPLACE TABLE perf_daily AS
WITH s AS (
  SELECT date, campaign, ad_set, sum(spend_inr) spend, sum(impressions) impressions, sum(clicks) clicks,
         sum(platform_leads) platform_leads
  FROM ads_clean GROUP BY ALL
), f AS (
  SELECT lead_date AS date, campaign, ad_set,
    count(*) leads, sum(reached_connected::INT) connected, sum(reached_quoted::INT) quoted,
    sum(booked::INT) bookings, sum(booked_package::INT) package_bookings, sum(cancelled::INT) cancellations,
    sum(margin_inr) margin, sum(revenue_inr) revenue, sum(junk_or_dup::INT) junk, sum(unreachable::INT) unreachable,
    sum(margin_lost) margin_lost, sum(exp_share) exp_share_sum
  FROM fact_lead WHERE is_paid AND campaign IS NOT NULL GROUP BY ALL
)
SELECT
  coalesce(s.date, f.date) AS date, coalesce(s.campaign, f.campaign) AS campaign, coalesce(s.ad_set, f.ad_set) AS ad_set,
  dc.platform, dc.campaign_type, dc.campaign_dest AS destination,
  coalesce(spend,0) spend, coalesce(impressions,0) impressions, coalesce(clicks,0) clicks,
  coalesce(platform_leads,0) platform_leads, coalesce(leads,0) leads, coalesce(connected,0) connected,
  coalesce(quoted,0) quoted, coalesce(bookings,0) bookings, coalesce(package_bookings,0) package_bookings,
  coalesce(cancellations,0) cancellations, coalesce(margin,0) margin, coalesce(revenue,0) revenue,
  coalesce(junk,0) junk, coalesce(unreachable,0) unreachable, coalesce(margin_lost,0) margin_lost,
  coalesce(exp_share_sum,0) exp_share_sum
FROM s FULL OUTER JOIN f ON s.date = f.date AND s.campaign = f.campaign AND s.ad_set = f.ad_set
LEFT JOIN dim_campaign dc ON dc.campaign = coalesce(s.campaign, f.campaign);
-- Lag-adjusted ("projected") margin for any slice = sum(margin) * sum(leads) / sum(exp_share_sum)
