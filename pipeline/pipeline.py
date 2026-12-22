"""WanderNest data pipeline: load raw data -> clean with DuckDB SQL -> marts + live data-quality log.

Source is either a Google Sheet (one tab per raw file, read via the CSV export URL) or a local folder of CSVs.
Every column is read as text so formatting problems in the source never crash the load; the SQL does the typing.
"""
from __future__ import annotations

import io
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

HERE = Path(__file__).resolve().parent
SQL_FILE = HERE / "clean.sql"
FX_USD_INR = 88.0  # derived from the data: Google CPC is ₹8.19 in INR months vs $0.093 in USD months -> ≈ ₹88/USD

TABLES = {"ads": "ad_spend_daily", "leads": "leads", "bookings": "bookings"}


@dataclass
class Source:
    kind: str                 # "gsheet" or "local"
    sheet_id: str | None = None   # one spreadsheet holding all three tabs, or ...
    gids: dict | None = None      # {"ads": "0", "leads": "123", "bookings": "456"}
    sheet_ids: dict | None = None  # ... one spreadsheet per table: {"ads": "<id>", "leads": "<id>", "bookings": "<id>"}
    folder: str | None = None


def _read_csv_text(buf) -> pd.DataFrame:
    df = pd.read_csv(buf, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    df.insert(0, "src_row", range(2, len(df) + 2))  # matches the row number in the sheet (row 1 = header)
    return df


def load_raw(src: Source) -> dict[str, pd.DataFrame]:
    out = {}
    for key, fname in TABLES.items():
        if src.kind == "gsheet":
            sid = (src.sheet_ids or {}).get(key) or src.sheet_id
            url = (f"https://docs.google.com/spreadsheets/d/{sid}/export"
                   f"?format=csv&gid={src.gids[key]}")
            with urllib.request.urlopen(url, timeout=120) as r:
                out[key] = _read_csv_text(io.BytesIO(r.read()))
        else:
            out[key] = _read_csv_text(Path(src.folder) / f"{fname}.csv")
    return out


def build(raw: dict[str, pd.DataFrame], fx: float = FX_USD_INR) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.register("raw_ads_df", raw["ads"])
    con.register("raw_leads_df", raw["leads"])
    con.register("raw_bookings_df", raw["bookings"])
    con.execute("CREATE TABLE raw_ads AS SELECT * FROM raw_ads_df")
    con.execute("CREATE TABLE raw_leads AS SELECT * FROM raw_leads_df")
    con.execute("CREATE TABLE raw_bookings AS SELECT * FROM raw_bookings_df")
    sql = SQL_FILE.read_text().replace("{fx_usd_inr}", str(fx))
    con.execute(sql)
    return con


# --------------------------------------------------------------------------------------------
# Live data-quality log: every check is a SQL query re-run on each refresh, so counts move with the data.
# rows = rows affected, inr = ₹ affected (NULL where money is not the right measure).
# --------------------------------------------------------------------------------------------
DQ_CHECKS = [
    # ---------------- ad_spend_daily ----------------
    dict(id="A1", file="ad_spend_daily", issue="Platform labelled 4 ways (Meta / Facebook Ads / Google / google)",
         found="Distinct values of platform", fix="Mapped to Meta / Google via lookup table",
         rows="SELECT count(*) FROM ads_typed WHERE platform_raw NOT IN ('Meta','Google')",
         inr="SELECT sum(spend_num * CASE WHEN currency='USD' THEN {fx} ELSE 1 END) FROM ads_typed WHERE platform_raw NOT IN ('Meta','Google')"),
    dict(id="A2", file="ad_spend_daily", issue="Trailing spaces in campaign names ('GGL_japan_search ') split one campaign into two",
         found="Campaign count 102 vs 51 after TRIM", fix="TRIM() before every join",
         rows="SELECT count(*) FROM ads_typed WHERE campaign_raw <> trim(campaign_raw)",
         inr="SELECT sum(spend_num * CASE WHEN currency='USD' THEN {fx} ELSE 1 END) FROM ads_typed WHERE campaign_raw <> trim(campaign_raw)"),
    dict(id="A3", file="ad_spend_daily", issue="Spend stored as text with ₹ symbol and thousands commas ('₹11,837.02')",
         found="Values that fail numeric cast", fix="Strip non-numeric characters, then cast",
         rows="SELECT count(*) FROM ads_typed WHERE try_cast(spend_text AS DOUBLE) IS NULL",
         inr="SELECT sum(spend_num) FROM ads_typed WHERE try_cast(spend_text AS DOUBLE) IS NULL"),
    dict(id="A4", file="ad_spend_daily", issue="Google search accounts billed in USD from 1 Oct (10 campaigns); summing as-is understates Oct–Nov Google spend ~88×",
         found="currency column + CPC drops from ₹8.2 to 0.09 in Oct", fix="Converted at ₹88/USD (rate implied by unchanged CPC; matches market rate)",
         rows="SELECT count(*) FROM ads_typed WHERE currency='USD'",
         inr="SELECT sum(spend_num)*({fx}-1) FROM ads_typed WHERE currency='USD'"),
    dict(id="A5", file="ad_spend_daily", issue="Negative impressions (sign flipped) while clicks are normal",
         found="impressions < 0", fix="ABS(); CTR then matches the ad set's normal range",
         rows="SELECT count(*) FROM ads_typed WHERE impressions_raw < 0", inr=None),
    dict(id="A6", file="ad_spend_daily", issue="Same ad set + day appears twice (4–10 May exported twice, some with different platform/campaign spelling)",
         found="Duplicate (date, platform, campaign, ad_set) after normalising", fix="Kept first row per key",
         rows="SELECT count(*) - (SELECT count(*) FROM ads_clean) FROM ads_typed WHERE date IS NOT NULL",
         inr="SELECT (SELECT sum(spend_num * CASE WHEN currency='USD' THEN {fx} ELSE 1 END) FROM ads_typed) - (SELECT sum(spend_inr) FROM ads_clean)"),
    dict(id="A7", file="ad_spend_daily", issue="Missing days: META_kerala_retarget has no spend rows 5–25 Jun (21 days)",
         found="Day coverage per ad set (every other ad set has all 334 days)", fix="Checked CRM: zero leads on that UTM in the gap either → a real pause, not lost rows; no imputation. Rows = CRM leads in the gap",
         rows="SELECT count(*) FROM fact_lead WHERE campaign='META_kerala_retarget' AND lead_date BETWEEN DATE '2026-06-05' AND DATE '2026-06-25'", inr=None),
    dict(id="A8", file="ad_spend_daily", issue="Platform-reported leads ≠ CRM leads (platforms over-count, worst on Meta instant forms)",
         found="sum(platform_leads) vs CRM leads per campaign", fix="CRM is source of truth; gap shown as a metric (not a cleaning edit)",
         rows="SELECT sum(platform_leads) - (SELECT count(*) FROM fact_lead WHERE is_paid AND campaign IS NOT NULL) FROM ads_clean", inr=None),

    dict(id="A9", file="ad_spend_daily × leads", issue="Meta→CRM lead sync outage 14–17 Aug: Meta counted leads and spent money, CRM received zero Meta leads (other sources normal)",
         found="Daily platform_leads vs CRM leads by platform; CRM = 0 on 4 days", fix="Not imputed (leads never reached sales, so the loss is real). Spend kept; days flagged; live alert fires on any repeat. Rows = Meta leads lost",
         rows="SELECT sum(platform_leads) FROM (SELECT date, platform, sum(platform_leads) platform_leads, sum(leads) leads FROM perf_daily GROUP BY ALL) WHERE leads = 0 AND platform_leads >= 20",
         inr="SELECT sum(spend) FROM (SELECT date, platform, sum(spend) spend, sum(platform_leads) platform_leads, sum(leads) leads FROM perf_daily GROUP BY ALL) WHERE leads = 0 AND platform_leads >= 20"),

    # ---------------- leads ----------------
    dict(id="L1", file="leads", issue="Same lead_id twice — identical lead exported in a second date format",
         found="lead_id not unique; pairs differ only in created_at format", fix="Kept one row per lead_id",
         rows="SELECT count(*) - count(DISTINCT lead_id) FROM leads_typed", inr=None),
    dict(id="L2", file="leads", issue="created_at in 4 formats: ISO, ISO-UTC 'Z', DD/MM/YYYY hh:mm AM/PM (DD-first: day>12 occurs, month never)",
         found="Pattern profile of the column", fix="Parsed each format; UTC shifted +5:30 to IST",
         rows="SELECT count(*) FROM leads_dedup WHERE created_at_raw LIKE '%Z' OR created_at_raw LIKE '%/%'", inr=None),
    dict(id="L3", file="leads", issue="UTC timestamps would land on the wrong day (late-evening leads) without +5:30",
         found="Duplicate pairs: 14:19Z vs 19:49 local", fix="Converted to IST",
         rows="SELECT count(*) FROM leads_dedup WHERE created_at_raw LIKE '%Z' AND CAST(created_at AS DATE) <> CAST(try_strptime(trim(created_at_raw),'%Y-%m-%dT%H:%M:%SZ') AS DATE)", inr=None),
    dict(id="L4", file="leads", issue="Platform labelled 6 ways for paid (FB, Facebook, meta, Google Ads, google…)",
         found="Distinct values", fix="Lookup table",
         rows="SELECT count(*) FROM leads_dedup WHERE platform_raw NOT IN ('Meta','Google','Organic','Referral','Affiliate','Direct')", inr=None),
    dict(id="L5", file="leads", issue="Paid leads with lost utm_campaign (blank or '(not set)') but ad set kept",
         found="utm_campaign null while utm_adset present", fix="Recovered campaign from ad set (each ad set belongs to exactly one campaign)",
         rows="SELECT count(*) FROM leads_clean WHERE attribution_note='campaign recovered from ad set'", inr=None),
    dict(id="L6", file="leads", issue="Campaign renamed in CRM UTMs (META_bali_static_offer_v2) — not in ad spend, so its leads had no cost",
         found="utm_campaign values missing from spend file", fix="Mapped to META_bali_static_offer via ad set bali_broad_all",
         rows="SELECT count(*) FROM leads_clean WHERE attribution_note='renamed campaign mapped via ad set'", inr=None),
    dict(id="L7", file="leads", issue="Destination spelt 21 ways (UAE→Dubai, Srinagar→Kashmir, 'Indonesia - Bali', 'Europe Tours', case/space)",
         found="Distinct values", fix="Lookup table to 12 destinations",
         rows="SELECT count(*) FROM leads_dedup WHERE lead_destination_raw <> lead_destination", inr=None),
    dict(id="L8", file="leads", issue="City spelt many ways (Bombay, BLR, Madras, Calcutta, Gurgaon, 'mumbai ', MUMBAI…) and blanks",
         found="Distinct values (39)", fix="Lookup table; blanks → 'Unknown'",
         rows="SELECT count(*) FROM leads_dedup WHERE city_raw <> city", inr=None),
    dict(id="L9", file="leads", issue="Test leads (city='Test', id WNTE…) in production data",
         found="City value + ID prefix", fix="Excluded from all counts",
         rows="SELECT count(*) FROM leads_clean WHERE is_test", inr=None),
    dict(id="L10", file="leads", issue="Form double-submits: same phone, new lead_id (WN95…) ~17 min later — inflates leads, deflates CPL",
         found="phone_hash repeated within 24h", fix="Counted once (first enquiry kept)",
         rows="SELECT count(*) FROM leads_clean WHERE is_resubmit AND NOT is_test", inr=None),
    dict(id="L11", file="leads", issue="Stage in mixed case / spaces ('CONNECTED', 'not reachable')",
         found="Distinct values (14 for 6 stages)", fix="lower() + spaces→underscores",
         rows="SELECT count(*) FROM raw_leads WHERE stage <> lower(replace(trim(stage),' ','_'))", inr=None),
    dict(id="L12", file="leads", issue="Blank age_band and city (form fields optional)",
         found="Blank counts", fix="Labelled 'Unknown'; kept in totals",
         rows="SELECT count(*) FROM leads_dedup WHERE age_band='Unknown' OR city='Unknown'", inr=None),
    dict(id="L13", file="leads", issue="Booked leads whose CRM stage still says not_reachable / junk / yet_to_contact (stale CRM)",
         found="Join bookings → leads", fix="Booking overrides stage in the funnel",
         rows="SELECT count(*) FROM fact_lead WHERE has_booking AND stage NOT IN ('connected','quoted')", inr=None),

    # ---------------- bookings ----------------
    dict(id="B1", file="bookings", issue="Exact duplicate booking rows",
         found="booking_id not unique; whole row identical", fix="Kept one",
         rows="SELECT count(*) - count(DISTINCT booking_id) FROM bookings_typed",
         inr="SELECT sum(margin_raw) FROM (SELECT margin_raw, row_number() OVER (PARTITION BY booking_id ORDER BY src_row) rn FROM bookings_typed WHERE status='confirmed') WHERE rn > 1"),
    dict(id="B2", file="bookings", issue="Destination spelt 21 ways (same as leads)",
         found="Distinct values", fix="Same lookup table",
         rows="SELECT count(*) FROM bookings_clean WHERE destination_raw <> destination", inr=None),
    dict(id="B3", file="bookings", issue="Gross revenue inflated ~100× (₹3.0 cr for one Maldives trip; margin 0.35% vs normal 16%)",
         found="Revenue per traveller > ₹5 lakh (real max ≈ ₹2.2 lakh)", fix="Divided by 100; margin untouched (it is consistent)",
         rows="SELECT count(*) FROM bookings_clean WHERE revenue_inflated",
         inr="SELECT sum(gross_raw - gross_revenue_inr) FROM bookings_clean WHERE revenue_inflated"),
    dict(id="B4", file="bookings", issue="Cancelled/refunded rows carry negative margin (mirror of the margin never earned)",
         found="All non-confirmed rows have margin < 0, ≈ –1× normal margin %", fix="Net margin = 0 for them (counting the reversal would double-penalise); cancellation tracked separately",
         rows="SELECT count(*) FROM bookings_clean WHERE NOT is_confirmed",
         inr="SELECT -sum(margin_raw) FROM bookings_clean WHERE NOT is_confirmed"),
    dict(id="B5", file="bookings", issue="Booking dated before its own lead (year keyed as 2025, one in Dec-2024)",
         found="booking_datetime < lead created_at", fix="Year +1 (floored at the lead date)",
         rows="SELECT count(*) FROM bookings_clean WHERE date_before_lead",
         inr="SELECT sum(net_margin_inr) FROM bookings_clean WHERE date_before_lead"),
    dict(id="B6", file="bookings", issue="Bookings whose lead_id does not exist in the CRM (WN90… IDs)",
         found="Anti-join to leads", fix="Kept in company totals, shown as 'unattributed'; excluded from campaign ROAS",
         rows="SELECT count(*) FROM bookings_clean WHERE NOT lead_found",
         inr="SELECT sum(net_margin_inr) FROM bookings_clean WHERE NOT lead_found"),
    dict(id="B7", file="bookings", issue="flight_only bookings (~3% margin) mixed with packages (~16%)",
         found="product_type split", fix="Kept; margin is used (not bookings count), and package-only bookings shown separately",
         rows="SELECT count(*) FROM bookings_clean WHERE product_type='flight_only'",
         inr="SELECT sum(net_margin_inr) FROM bookings_clean WHERE product_type='flight_only'"),
    dict(id="B8", file="bookings", issue="Recent cohorts incomplete: median lead→booking lag ≈ 20 days, 95th pct ≈ 66 days; data ends 7 Dec",
         found="Lag distribution of mature cohorts", fix="Dashboard shows expected completeness per month and a lag-adjusted ROAS; flags Oct–Nov as provisional",
         rows="SELECT count(*) FROM fact_lead WHERE lead_date >= DATE '2026-10-01'", inr=None),
]


def dq_log(con: duckdb.DuckDBPyConnection, fx: float = FX_USD_INR) -> pd.DataFrame:
    rows = []
    for c in DQ_CHECKS:
        def run(q):
            if not q:
                return None
            try:
                v = con.execute(q.replace("{fx}", str(fx))).fetchone()[0]
                return float(v) if v is not None else 0.0
            except Exception as e:  # a broken check must never take the dashboard down
                return None
        rows.append({"ID": c["id"], "File": c["file"], "Issue": c["issue"], "How found": c["found"],
                     "Rows affected": run(c["rows"]), "₹ affected": run(c.get("inr")), "Fix": c["fix"]})
    return pd.DataFrame(rows)


def local_source() -> Source:
    folder = os.environ.get("WN_DATA_DIR") or str(
        HERE.parent.parent / "Growth_Associate_Assignment" / "Growth_Associate_Assignment" / "data")
    return Source(kind="local", folder=folder)


if __name__ == "__main__":
    import time
    t = time.time()
    raw = load_raw(local_source())
    con = build(raw)
    print(f"built in {time.time()-t:.1f}s")
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 70)
    print(dq_log(con)[["ID", "Issue", "Rows affected", "₹ affected"]].to_string())
    for t_ in ["ads_clean", "leads_clean", "bookings_clean", "fact_lead", "perf_daily"]:
        print(t_, con.execute(f"SELECT count(*) FROM {t_}").fetchone()[0])
    print(con.execute("""SELECT date_trunc('month',lead_date) m, round(avg(exp_share),3) completeness
        FROM fact_lead GROUP BY 1 ORDER BY 1""").df())
