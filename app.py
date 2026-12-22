"""WanderNest — Marketing performance dashboard (live).

Data flow on every refresh:  Google Sheet (raw, editable)  ->  pipeline/clean.sql in DuckDB  ->  this page.
Run locally:  streamlit run app.py      (reads ../Growth_Associate_Assignment/.../data/*.csv if no sheet is configured)
"""
from __future__ import annotations

import datetime as dt
import os
import time
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from pipeline.pipeline import FX_USD_INR, Source, build, dq_log, load_raw, local_source

st.set_page_config(page_title="WanderNest · Marketing performance", page_icon="🧭", layout="wide")

# ----------------------------------------------------------------------------- palette (validated reference palette)
C_META, C_GOOGLE, C_OTHER = "#257de0", "#f47230", "#00b894"
PLATFORM_COLOR = {"Meta": C_META, "Google": C_GOOGLE}
C_GOOD, C_WARN, C_CRIT, C_MUTED = "#0aac23", "#fbb315", "#dc3c3d", "#9c9c9c"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

st.markdown("""
<style>
.block-container {padding-top: 1.2rem;}
div[data-testid="stMetricValue"] {font-size: 1.55rem;}
.alert {border-left: 5px solid; padding: 0.45rem 0.8rem; margin: 0.3rem 0; border-radius: 4px; background: #ffffff; color:#191919; border-top: 1px solid #d6e2f0; border-right: 1px solid #d6e2f0; border-bottom: 1px solid #d6e2f0;}
.alert.crit {border-left-color: #dc3c3d;} .alert.warn {border-left-color: #fbb315;} .alert.good {border-left-color: #0aac23;} .alert.info {border-left-color:#257de0;}
.alert b {font-weight: 650;}
.small {font-size: 0.85rem; color: #666;}
/* app chrome */
header[data-testid="stHeader"] {background: rgba(243,247,252,0.85); backdrop-filter: blur(6px);}
section[data-testid="stSidebar"] {border-right: 1px solid #d6e2f0;}
section[data-testid="stSidebar"] h3 {color:#0b3d78; letter-spacing: 0.2px;}
.block-container {max-width: 1500px;}
/* page title */
.block-container h2 {color:#0b3d78; border-bottom: 3px solid #257de0; padding-bottom: 0.35rem; margin-bottom: 0.4rem;}
/* section headlines */
.block-container h4 {color:#0b3d78; background: #ffffff;
  border: 1px solid #d6e2f0; border-left: 6px solid #257de0; border-radius: 6px;
  padding: 0.45rem 0.8rem !important; margin: 1.1rem 0 0.7rem 0;}
/* KPI cards */
div[data-testid="stMetric"] {border: 1px solid #d6e2f0; border-top: 4px solid #257de0; border-radius: 8px;
  padding: 0.6rem 0.8rem; background: #ffffff; box-shadow: 0 1px 2px rgba(16,24,40,0.05);}
/* charts and tables get a framed card */
div[data-testid="stPlotlyChart"], div[data-testid="stDataFrame"] {border: 1px solid #dfe5ec; border-radius: 8px;
  padding: 6px; background: #ffffff; box-shadow: 0 1px 2px rgba(16,24,40,0.05);}
/* tabs */
/* tabs: pill bar */
div[data-baseweb="tab-list"] {gap: 6px; background: #ffffff; padding: 6px; border-radius: 10px; border: 1px solid #dfe5ec;}
div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"] {display: none;}
button[data-baseweb="tab"] {padding: 0.45rem 1rem; border-radius: 7px; background: transparent; height: auto;
  transition: background-color 0.2s ease, color 0.2s ease, box-shadow 0.2s ease;}
button[data-baseweb="tab"] p {font-weight: 600; font-size: 0.92rem; color: #4a5565; transition: color 0.2s ease;}
button[data-baseweb="tab"]:hover {background: #e3ecf8;}
button[data-baseweb="tab"]:hover p {color: #0b3d78;}
button[data-baseweb="tab"][aria-selected="true"] {background: #257de0; box-shadow: 0 2px 6px rgba(37,125,224,0.35);}
button[data-baseweb="tab"][aria-selected="true"] p {color: #ffffff;}
/* smooth hover on cards */
div[data-testid="stMetric"], div[data-testid="stPlotlyChart"], div[data-testid="stDataFrame"], .alert {
  transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;}
div[data-testid="stMetric"]:hover, div[data-testid="stPlotlyChart"]:hover, div[data-testid="stDataFrame"]:hover {
  box-shadow: 0 6px 16px rgba(16,24,40,0.10); border-color: #b9d2f0;}
div[data-testid="stMetric"]:hover, .alert:hover {transform: translateY(-2px);}
/* smooth plotly tooltip and bar highlight */
.js-plotly-plot .hoverlayer .hovertext {transition: opacity 0.15s ease; filter: drop-shadow(0 2px 4px rgba(0,0,0,0.12));}
.js-plotly-plot .bars .point path {transition: opacity 0.2s ease;}
</style>""", unsafe_allow_html=True)


# ----------------------------------------------------------------------------- data
def _source() -> Source:
    try:
        sec = st.secrets.get("gsheet", None)
    except Exception:
        sec = None
    if sec and (sec.get("sheet_id") or sec.get("sheet_id_ads")):
        keys = ("ads", "leads", "bookings")
        return Source(kind="gsheet", sheet_id=sec.get("sheet_id"),
                      sheet_ids={k: sec.get(f"sheet_id_{k}") for k in keys},
                      gids={k: str(sec.get(f"gid_{k}", "0")) for k in keys})
    return local_source()


@st.cache_resource(ttl=300, show_spinner="Loading raw data from the source and re-running the cleaning SQL…")
def get_data(_nonce: int):
    src = _source()
    t0 = time.time()
    raw = load_raw(src)
    con = build(raw, FX_USD_INR)
    info = {
        "source": "Google Sheet" if src.kind == "gsheet" else "Local CSV files",
        "loaded_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%d %b %Y, %H:%M IST"),
        "seconds": round(time.time() - t0, 1),
        "raw_rows": {k: len(v) for k, v in raw.items()},
    }
    return con, info


if "nonce" not in st.session_state:
    st.session_state.nonce = 0

con, info = get_data(st.session_state.nonce)


def q(sql: str, params=None) -> pd.DataFrame:
    return con.cursor().execute(sql, params or []).df()


# ----------------------------------------------------------------------------- sidebar: source + filters
with st.sidebar:
    st.markdown("### WanderNest")
    st.caption(f"Source: **{info['source']}** · loaded {info['loaded_at']} ({info['seconds']}s)")
    if st.button("Reload data now", width="stretch", help="Re-reads the sheet and re-runs every cleaning step"):
        st.session_state.nonce += 1
        st.rerun()
    st.caption("Auto-reloads every 5 minutes.")
    st.divider()

    bounds = q("SELECT min(date) a, max(date) b FROM perf_daily WHERE date IS NOT NULL").iloc[0]
    dmin, dmax = pd.Timestamp(bounds.a).date(), pd.Timestamp(bounds.b).date()
    dr = st.date_input("Date range (spend date = lead date)", value=(dmin, dmax), min_value=dmin, max_value=dmax)
    d0, d1 = (dr if isinstance(dr, (list, tuple)) and len(dr) == 2 else (dmin, dmax))

    plats = q("SELECT DISTINCT platform FROM perf_daily WHERE platform IS NOT NULL ORDER BY 1").platform.tolist()
    dests = q("SELECT DISTINCT destination FROM perf_daily WHERE destination IS NOT NULL ORDER BY 1").destination.tolist()
    types = q("SELECT DISTINCT campaign_type FROM perf_daily WHERE campaign_type IS NOT NULL ORDER BY 1").campaign_type.tolist()
    f_plat = st.multiselect("Platform", plats, placeholder="All platforms")
    f_dest = st.multiselect("Destination", dests, placeholder="All destinations")
    f_type = st.multiselect("Campaign type", types, placeholder="All types")

    with st.expander("Alert thresholds"):
        th_roas = st.number_input("Flag ROAS (projected) below", value=1.0, step=0.1)
        th_spend = st.number_input("…only if spend at least ₹", value=50000, step=10000)
        th_fat = st.slider("Creative fatigue: CTR last 14d vs prior 60d ≤", 0.5, 0.95, 0.80, 0.05)
        th_junk = st.slider("Junk / duplicate lead rate ≥", 0.05, 0.40, 0.15, 0.01)


def where(alias: str = "", extra: str = "", date_from=None, date_to=None):
    p = f"{alias}." if alias else ""
    cond = [f"{p}date BETWEEN ? AND ?"]
    params = [date_from or d0, date_to or d1]
    for col, vals in (("platform", f_plat), ("destination", f_dest), ("campaign_type", f_type)):
        if vals:
            cond.append(f"{p}{col} IN ({','.join(['?'] * len(vals))})")
            params += list(vals)
    if extra:
        cond.append(extra)
    return " AND ".join(cond), params


AGG = """
  sum(spend) spend, sum(impressions) impressions, sum(clicks) clicks, sum(platform_leads) platform_leads,
  sum(leads) leads, sum(connected) connected, sum(quoted) quoted, sum(bookings) bookings,
  sum(package_bookings) package_bookings, sum(cancellations) cancellations, sum(margin) margin, sum(revenue) revenue,
  sum(junk) junk, sum(unreachable) unreachable, sum(exp_share_sum) exp_share_sum
"""


def add_metrics(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    nz = lambda s: s.where(s != 0)
    d["CPL"] = d.spend / nz(d.leads)
    d["Lead→booking %"] = 100 * d.bookings / nz(d.leads)
    d["Cost/booking"] = d.spend / nz(d.bookings)
    d["ROAS (margin)"] = d.margin / nz(d.spend)
    d["completeness"] = d.exp_share_sum / nz(d.leads)
    d["Projected margin"] = d.margin / nz(d.completeness)
    d["Projected ROAS"] = d["Projected margin"] / nz(d.spend)
    d["Margin/lead"] = d["Projected margin"] / nz(d.leads)
    d["Contact rate %"] = 100 * d.connected / nz(d.leads)
    d["Junk %"] = 100 * d.junk / nz(d.leads)
    d["CTR %"] = 100 * d.clicks / nz(d.impressions)
    d["Platform/CRM leads"] = d.platform_leads / nz(d.leads)
    d["Profit after ads"] = d["Projected margin"] - d.spend
    return d


def inr(x, dec=0):
    if pd.isna(x):
        return "–"
    a = abs(x)
    s = "-" if x < 0 else ""
    if a >= 1e7:
        return f"{s}₹{a/1e7:.2f} cr"
    if a >= 1e5:
        return f"{s}₹{a/1e5:.1f} L"
    return f"{s}₹{a:,.{dec}f}"


def fig_base(fig: go.Figure, h=320, yfmt=None, ytitle=None):
    fig.update_layout(height=h, margin=dict(l=80, r=30, t=50, b=70), plot_bgcolor="white", paper_bgcolor="white",
                      font=dict(color=INK, size=12), legend=dict(orientation="h", y=1.12, x=0),
                      hoverlabel=dict(bgcolor="white", font=dict(color=INK, size=13), bordercolor="#b9d2f0", align="left"),
                      hoverdistance=30, spikedistance=-1, bargap=0.25, transition=dict(duration=300, easing="cubic-in-out"))
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickfont=dict(color=INK2), automargin=True, title_standoff=12,
                     showspikes=True, spikemode="across", spikethickness=1, spikecolor="#b9c4d0", spikedash="dot")
    fig.update_yaxes(gridcolor=GRID, zeroline=False, tickfont=dict(color=INK2), tickformat=yfmt, automargin=True,
                     title_standoff=10)
    if ytitle is not None:
        fig.update_yaxes(title=ytitle)
    return fig


w, pw = where()
tot = add_metrics(q(f"SELECT {AGG} FROM perf_daily WHERE {w}", pw)).iloc[0]

# previous period of equal length, for deltas
span = (pd.Timestamp(d1) - pd.Timestamp(d0)).days + 1
p1 = pd.Timestamp(d0) - pd.Timedelta(days=1)
p0 = p1 - pd.Timedelta(days=span - 1)
wp, pp = where(date_from=p0.date(), date_to=p1.date())
prev = add_metrics(q(f"SELECT {AGG} FROM perf_daily WHERE {wp}", pp)).iloc[0]
has_prev = p0.date() >= dmin

# ----------------------------------------------------------------------------- header
st.markdown("## WanderNest · Marketing performance")
st.markdown(f"<span class='small'>{d0:%d %b %Y} → {d1:%d %b %Y} · paid media (Meta + Google) · margin is net of "
            f"cancellations and attributed to the day the lead arrived · "
            f"{'all filters off' if not (f_plat or f_dest or f_type) else 'filters on'}</span>", unsafe_allow_html=True)

comp = tot.completeness
if pd.notna(comp) and comp < 0.97:
    st.warning(f"⏳ **Bookings still arriving.** Leads in this range have had time to produce only "
               f"**{comp:.0%}** of the bookings they normally produce (lead→booking lag: median ≈ 19 days, "
               f"≈ 40 days for Japan / Europe / Maldives). Reported margin {inr(tot.margin)} is a floor; "
               f"**projected** margin {inr(tot['Projected margin'])} scales it up using each destination's historical lag curve.",
               icon=None)

tabs = st.tabs(["Monday view", "Funnel", "Breakdown", "Trends", "Demand & customers",
                "Data quality log", "Issues & fixes", "Definitions"])

# ============================================================================= TAB 1: Monday view
with tabs[0]:
    def delta(cur, old, pct=True, invert=False):
        if not has_prev or pd.isna(cur) or pd.isna(old) or old == 0:
            return None
        return f"{(cur/old-1):+.0%}" if pct else f"{cur-old:+.2f}"

    k = st.columns(8)
    k[0].metric("Spend", inr(tot.spend), delta(tot.spend, prev.spend), delta_color="off")
    k[1].metric("CRM leads", f"{tot.leads:,.0f}", delta(tot.leads, prev.leads), delta_color="off")
    k[2].metric("CPL", inr(tot.CPL), delta(tot.CPL, prev.CPL), delta_color="inverse")
    k[3].metric("Lead→booking", f"{tot['Lead→booking %']:.2f}%", delta(tot['Lead→booking %'], prev['Lead→booking %']))
    k[4].metric("Cost / booking", inr(tot['Cost/booking']), delta(tot['Cost/booking'], prev['Cost/booking']), delta_color="inverse")
    k[5].metric("Margin (net)", inr(tot.margin), delta(tot.margin, prev.margin))
    k[6].metric("ROAS on margin", f"{tot['ROAS (margin)']:.2f}×", delta(tot['ROAS (margin)'], prev['ROAS (margin)'], pct=False))
    k[7].metric("Projected ROAS", f"{tot['Projected ROAS']:.2f}×",
                delta(tot['Projected ROAS'], prev['Projected ROAS'], pct=False),
                help="ROAS after adding the bookings recent leads are still expected to produce (per-destination lag curve).")
    k2 = st.columns(8)
    k2[0].metric("Margin per lead", inr(tot['Margin/lead']), help="Own metric #1: the most we can pay for a lead and break even. Compare with CPL.")
    k2[1].metric("Contact rate", f"{tot['Contact rate %']:.1f}%", help="Own metric #2: share of leads sales actually spoke to. Reads lead quality in days, not the 3–6 weeks bookings take.")
    k2[2].metric("Platform ÷ CRM leads", f"{tot['Platform/CRM leads']:.2f}", help="Own metric #3: >1 means the ad platform claims leads our CRM never received (tracking break or junk).")
    k2[3].metric("Profit after ad spend", inr(tot['Profit after ads']), help="Projected margin − spend.")
    k2[4].metric("Junk / duplicate", f"{tot['Junk %']:.1f}%")
    k2[5].metric("CTR", f"{tot['CTR %']:.2f}%")
    k2[6].metric("Bookings", f"{tot.bookings:,.0f}")
    k2[7].metric("Data completeness", f"{comp:.0%}" if pd.notna(comp) else "–")
    if has_prev:
        st.caption(f"Deltas compare with the previous {span} days ({p0:%d %b} – {p1:%d %b}).")

    # ---------------- alerts (rules re-evaluated on every refresh)
    st.markdown("#### What needs attention")
    alerts = []

    a_sets = add_metrics(q(f"""SELECT campaign, ad_set, any_value(platform) platform, any_value(destination) destination,
             any_value(campaign_type) campaign_type, {AGG} FROM perf_daily WHERE {w} GROUP BY 1,2""", pw))

    # A. money-losing ad sets
    losers = a_sets[(a_sets["Projected ROAS"] < th_roas) & (a_sets.spend >= th_spend)].sort_values("Profit after ads")
    if len(losers):
        loss = losers["Profit after ads"].sum()
        alerts.append(("crit", f"<b>{len(losers)} ad sets return less margin than they cost</b> (projected ROAS &lt; {th_roas:.1f}×). "
                       f"They took {inr(losers.spend.sum())} ({losers.spend.sum()/tot.spend:.0%} of spend) and lost {inr(-loss)} after ad cost. "
                       f"Worst: {', '.join(losers.ad_set.head(3))}."))
    # B. spend with zero bookings (mature only)
    zero = a_sets[(a_sets.bookings == 0) & (a_sets.spend >= 2 * th_spend) & (a_sets.completeness > 0.8)]
    if len(zero):
        alerts.append(("crit", f"<b>{len(zero)} ad set(s) spent {inr(zero.spend.sum())} with zero bookings</b>: "
                       f"{', '.join(zero.ad_set + ' (' + zero.campaign + ')')}."))
    # C. tracking / CRM sync break
    brk = q(f"""SELECT date, platform, sum(platform_leads) pl, sum(leads) crm, sum(spend) sp FROM perf_daily WHERE {w}
                GROUP BY 1,2 HAVING sum(platform_leads) >= 20 AND sum(leads) < 0.5 * sum(platform_leads) ORDER BY 1""", pw)
    if len(brk):
        alerts.append(("crit", f"<b>Lead tracking broke on {len(brk)} platform-day(s)</b>: platforms reported {brk.pl.sum():,.0f} leads, "
                       f"CRM received {brk.crm.sum():,.0f} ({', '.join(sorted(set(brk.platform)))}; "
                       f"{pd.Timestamp(brk.date.min()):%d %b} – {pd.Timestamp(brk.date.max()):%d %b}). {inr(brk.sp.sum())} of spend produced leads sales never saw."))
    # D. creative fatigue
    fat = q(f"""WITH x AS (SELECT campaign, ad_set, date, clicks, impressions, max(date) OVER () mx FROM perf_daily WHERE {w})
            SELECT campaign, ad_set,
              sum(clicks) FILTER (WHERE date > mx - 14) / nullif(sum(impressions) FILTER (WHERE date > mx - 14),0) ctr_recent,
              sum(clicks) FILTER (WHERE date <= mx - 14 AND date > mx - 74) / nullif(sum(impressions) FILTER (WHERE date <= mx - 14 AND date > mx - 74),0) ctr_base
            FROM x GROUP BY 1,2""", pw)
    fat = fat[(fat.ctr_recent / fat.ctr_base) <= th_fat].assign(r=lambda d: d.ctr_recent / d.ctr_base).sort_values("r")
    if len(fat):
        alerts.append(("warn", f"<b>Creative fatigue in {len(fat)} ad set(s)</b> — CTR in the last 14 days fell to "
                       + "; ".join(f"{r.ad_set} {r.ctr_recent:.2%} (was {r.ctr_base:.2%})" for r in fat.head(3).itertuples())
                       + ". Refresh the creative or cap frequency."))
    # E. junk
    junky = a_sets[(a_sets["Junk %"] >= 100 * th_junk) & (a_sets.leads >= 100)]
    if len(junky):
        alerts.append(("warn", f"<b>High junk rate</b> in {len(junky)} ad set(s): "
                       + ", ".join(f"{r['ad_set']} ({r['Junk %']:.0f}%)" for r in junky.to_dict("records"))))
    # F. budget drifting to losers
    dest_now = add_metrics(q(f"SELECT destination, {AGG} FROM perf_daily WHERE {w} GROUP BY 1", pw))
    bad_dest = dest_now[dest_now["Projected ROAS"] < 1]
    if len(bad_dest) and tot.spend:
        alerts.append(("warn", f"<b>{bad_dest.spend.sum()/tot.spend:.0%} of spend went to destinations that lose money</b> "
                       f"({', '.join(bad_dest.destination)}; projected ROAS "
                       f"{', '.join(f'{x:.2f}×' for x in bad_dest['Projected ROAS'])})."))
    # G. top performers (so the page also says where to put money)
    stars = a_sets[(a_sets.spend >= th_spend)].nlargest(3, "Projected ROAS")
    if len(stars):
        alerts.append(("good", "<b>Scale candidates</b> (highest projected ROAS): "
                       + "; ".join(f"{r['ad_set']} {r['Projected ROAS']:.1f}×" for r in stars.to_dict("records"))))
    if not alerts:
        alerts.append(("good", "No alerts for this selection."))
    icon = {"crit": "🔴 Critical", "warn": "🟠 Warning", "good": "🟢 Opportunity", "info": "🔵 Info"}
    for lvl, msg in alerts:
        st.markdown(f"<div class='alert {lvl}'>{icon[lvl]} · {msg}</div>", unsafe_allow_html=True)

    # ---------------- watch list
    st.markdown("#### Watch list — ad sets ranked by money lost")
    wl = a_sets[a_sets.spend >= th_spend].copy()

    def status(r):
        if r["Projected ROAS"] < th_roas:
            return "🔴 Losing money"
        if r["Projected ROAS"] < 1.5:
            return "🟠 Thin margin"
        return "🟢 Healthy"
    wl["Status"] = wl.apply(status, axis=1)
    wl = wl.sort_values("Profit after ads")
    show = wl[["Status", "campaign", "ad_set", "spend", "leads", "CPL", "Margin/lead", "Lead→booking %", "Projected ROAS",
               "Profit after ads", "Contact rate %", "completeness"]].head(15)
    st.dataframe(show, hide_index=True, width="stretch", column_config={
        "spend": st.column_config.NumberColumn("Spend ₹", format="₹%.0f"),
        "leads": st.column_config.NumberColumn("Leads", format="%d"),
        "CPL": st.column_config.NumberColumn("CPL ₹", format="₹%.0f"),
        "Margin/lead": st.column_config.NumberColumn("Margin/lead ₹", format="₹%.0f"),
        "Lead→booking %": st.column_config.NumberColumn(format="%.2f%%"),
        "Projected ROAS": st.column_config.NumberColumn(format="%.2f×"),
        "Profit after ads": st.column_config.NumberColumn("Profit after ads ₹", format="₹%.0f"),
        "Contact rate %": st.column_config.NumberColumn(format="%.1f%%"),
        "completeness": st.column_config.ProgressColumn("Data complete", format="%.0f%%", min_value=0, max_value=1),
    })
    st.caption("When CPL is above margin per lead, the ad set loses money on every lead it buys.")

    # ---------------- monthly ROAS chart
    st.markdown("#### ROAS on margin by month — reported vs projected")
    mon = add_metrics(q(f"SELECT date_trunc('month', date) m, {AGG} FROM perf_daily WHERE {w} GROUP BY 1 ORDER BY 1", pw))
    fig = go.Figure()
    fig.add_bar(x=mon.m, y=mon["ROAS (margin)"], name="Reported (bookings so far)", marker_color=C_META,
                hovertemplate="%{x|%b %Y}<br>Reported %{y:.2f}×<extra></extra>")
    fig.add_scatter(x=mon.m, y=mon["Projected ROAS"], name="Projected (incl. bookings still to come)", mode="lines+markers",
                    line=dict(color=INK, width=2, dash="dot"), marker=dict(size=8),
                    hovertemplate="%{x|%b %Y}<br>Projected %{y:.2f}×<extra></extra>")
    fig.add_hline(y=1, line=dict(color=C_CRIT, width=1.5, dash="dash"), annotation_text="Break-even 1.0×",
                  annotation_position="bottom right", annotation_font_color=C_CRIT)
    for r in mon.to_dict("records"):
        if r["completeness"] < 0.95:
            fig.add_annotation(x=r["m"], y=r["ROAS (margin)"], text=f"{r['completeness']:.0%} in",
                               showarrow=False, yshift=12, font=dict(color=INK2, size=11))
    st.plotly_chart(fig_base(fig, 330, ".1f", "× margin per ₹ spent"), width="stretch", theme=None)

# ============================================================================= TAB 2: Funnel
with tabs[1]:
    st.markdown("#### Full funnel — impression to margin")
    fp = add_metrics(q(f"SELECT platform, {AGG} FROM perf_daily WHERE {w} GROUP BY 1 ORDER BY 1", pw))
    stages = [("Impressions", "impressions"), ("Clicks", "clicks"), ("Leads (CRM)", "leads"), ("Connected", "connected"),
              ("Quoted", "quoted"), ("Bookings", "bookings")]
    c1, c2 = st.columns([3, 2])
    with c1:
        fig = go.Figure()
        for r in fp.itertuples():
            vals = [getattr(r, s[1]) for s in stages]
            fig.add_bar(y=[s[0] for s in stages], x=vals, orientation="h", name=r.platform,
                        marker_color=PLATFORM_COLOR.get(r.platform, C_OTHER),
                        hovertemplate="%{y}: %{x:,.0f}<extra>" + r.platform + "</extra>")
        fig.update_xaxes(type="log", title="count (log scale)", dtick=1, tickformat="~s", showgrid=True, gridcolor=GRID)
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(fig_base(fig, 360), width="stretch", theme=None)
    with c2:
        rows = []
        for r in fp.itertuples():
            d = r._asdict()
            rows.append({"Platform": r.platform, "CTR": d["impressions"] and d["clicks"] / d["impressions"],
                         "Click→lead": d["clicks"] and d["leads"] / d["clicks"],
                         "Lead→connected": d["leads"] and d["connected"] / d["leads"],
                         "Connected→quoted": d["connected"] and d["quoted"] / d["connected"],
                         "Quoted→booked": d["quoted"] and d["bookings"] / d["quoted"],
                         "Margin/booking ₹": d["bookings"] and d["margin"] / d["bookings"],
                         "Spend ₹": d["spend"], "Margin ₹": d["margin"]})
        ft = pd.DataFrame(rows).set_index("Platform").T
        st.dataframe(ft.style.format(lambda v: (f"₹{v:,.0f}" if v > 50 else f"{v:.1%}") if isinstance(v, float) else v),
                     width="stretch")
        st.caption("Read across: where does each platform lose people? Meta buys cheap clicks and leads but loses them "
                   "at 'connected' and 'booked'; Google search leads are fewer and pricier but close far more often.")
    st.markdown("#### Funnel by campaign type")
    ft2 = add_metrics(q(f"SELECT campaign_type, {AGG} FROM perf_daily WHERE {w} GROUP BY 1", pw)).sort_values("Projected ROAS")
    st.dataframe(ft2[["campaign_type", "spend", "leads", "CPL", "Contact rate %", "Lead→booking %", "Cost/booking", "Margin/lead",
                      "Projected ROAS"]], hide_index=True, width="stretch", column_config={
        "spend": st.column_config.NumberColumn("Spend ₹", format="₹%.0f"), "CPL": st.column_config.NumberColumn(format="₹%.0f"),
        "Cost/booking": st.column_config.NumberColumn(format="₹%.0f"), "Margin/lead": st.column_config.NumberColumn(format="₹%.0f"),
        "Contact rate %": st.column_config.NumberColumn(format="%.1f%%"), "Lead→booking %": st.column_config.NumberColumn(format="%.2f%%"),
        "Projected ROAS": st.column_config.NumberColumn(format="%.2f×")})

# ============================================================================= TAB 3: Breakdown
with tabs[2]:
    dims = {"Platform": "platform", "Campaign type": "campaign_type", "Destination": "destination",
            "Campaign": "campaign", "Ad set": "campaign || ' › ' || ad_set", "Month": "strftime(date_trunc('month', date), '%Y-%m')"}
    cc = st.columns([2, 2, 3])
    dim = cc[0].selectbox("Break down by", list(dims), index=2)
    sort_by = cc[1].selectbox("Sort by", ["Projected ROAS", "spend", "Profit after ads", "CPL", "Margin/lead", "Lead→booking %"])
    bd = add_metrics(q(f"SELECT {dims[dim]} AS label, {AGG} FROM perf_daily WHERE {w} GROUP BY 1", pw))
    bd = bd.sort_values(sort_by, ascending=sort_by in ("Projected ROAS", "Profit after ads", "Margin/lead", "Lead→booking %"))

    lim = bd if dim != "Ad set" else bd.head(25)
    colors = [C_CRIT if v < 1 else (C_WARN if v < 1.5 else C_GOOD) for v in lim["Projected ROAS"].fillna(0)]
    fig = go.Figure(go.Bar(y=lim.label, x=lim["Projected ROAS"], orientation="h", marker_color=colors,
                           customdata=lim[["spend", "Profit after ads"]].values,
                           hovertemplate="%{y}<br>Projected ROAS %{x:.2f}×<br>Spend ₹%{customdata[0]:,.0f}<br>Profit after ads ₹%{customdata[1]:,.0f}<extra></extra>"))
    fig.add_vline(x=1, line=dict(color=INK, width=1, dash="dash"), annotation_text="break-even", annotation_font_color=INK2)
    fig.update_yaxes(autorange="reversed" if sort_by in ("Projected ROAS",) else True)
    fig.update_xaxes(title="Projected ROAS on margin (×)")
    st.plotly_chart(fig_base(fig, max(280, 22 * len(lim) + 60)), width="stretch", theme=None)
    st.caption("🔴 below 1.0× loses money · 🟠 1.0–1.5× thin · 🟢 ≥ 1.5× healthy")
    cols = ["label", "spend", "impressions", "clicks", "CTR %", "leads", "CPL", "Contact rate %", "Lead→booking %", "bookings",
            "Cost/booking", "margin", "Projected margin", "ROAS (margin)", "Projected ROAS", "Margin/lead", "Profit after ads",
            "Junk %", "Platform/CRM leads", "completeness"]
    st.dataframe(bd[cols].rename(columns={"label": dim}), hide_index=True, width="stretch", column_config={
        "spend": st.column_config.NumberColumn("Spend ₹", format="₹%.0f"), "CPL": st.column_config.NumberColumn("CPL ₹", format="₹%.0f"),
        "Cost/booking": st.column_config.NumberColumn("Cost/booking ₹", format="₹%.0f"),
        "margin": st.column_config.NumberColumn("Margin ₹", format="₹%.0f"),
        "Projected margin": st.column_config.NumberColumn("Projected margin ₹", format="₹%.0f"),
        "Margin/lead": st.column_config.NumberColumn("Margin/lead ₹", format="₹%.0f"),
        "Profit after ads": st.column_config.NumberColumn("Profit after ads ₹", format="₹%.0f"),
        "ROAS (margin)": st.column_config.NumberColumn(format="%.2f×"), "Projected ROAS": st.column_config.NumberColumn(format="%.2f×"),
        "CTR %": st.column_config.NumberColumn(format="%.2f%%"), "Contact rate %": st.column_config.NumberColumn(format="%.1f%%"),
        "Lead→booking %": st.column_config.NumberColumn(format="%.2f%%"), "Junk %": st.column_config.NumberColumn(format="%.1f%%"),
        "Platform/CRM leads": st.column_config.NumberColumn(format="%.2f"),
        "completeness": st.column_config.ProgressColumn("Data complete", format="%.0f%%", min_value=0, max_value=1)})
    st.download_button("⬇️ Download this table (CSV)", bd[cols].to_csv(index=False), f"wandernest_by_{dims[dim][:12]}.csv")

# ============================================================================= TAB 4: Trends
with tabs[3]:
    cc = st.columns([2, 2, 2])
    metric = cc[0].selectbox("Metric", ["Projected ROAS", "spend", "Projected margin", "CPL", "Lead→booking %", "Margin/lead",
                                        "CTR %", "Contact rate %", "leads"])
    grain = cc[1].radio("Grain", ["Week", "Month"], horizontal=True, index=1)
    split = cc[2].selectbox("Split by", ["platform", "campaign_type", "destination", "(none)"])
    g = "week" if grain == "Week" else "month"
    sc = "'All'" if split == "(none)" else split
    tr = add_metrics(q(f"SELECT date_trunc('{g}', date) t, {sc} s, {AGG} FROM perf_daily WHERE {w} GROUP BY 1,2 ORDER BY 1", pw))
    series = tr.s.unique().tolist()
    if len(series) > 8:
        st.info("More than 8 series — showing the 8 with the most spend. Use the filters to narrow down.")
        keep = tr.groupby("s").spend.sum().nlargest(8).index
        tr = tr[tr.s.isin(keep)]
    pal = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
    order = sorted(tr.s.unique())
    fig = go.Figure()
    for i, s in enumerate(order):
        d = tr[tr.s == s]
        color = PLATFORM_COLOR.get(s, pal[i % 8]) if split == "platform" else pal[i % 8]
        fig.add_scatter(x=d.t, y=d[metric], name=s, mode="lines+markers", line=dict(color=color, width=2), marker=dict(size=7))
    if metric == "Projected ROAS":
        fig.add_hline(y=1, line=dict(color=C_CRIT, width=1.2, dash="dash"))
    fig.update_layout(hovermode="x unified")
    st.plotly_chart(fig_base(fig, 380), width="stretch", theme=None)
    st.caption("Margin metrics for the last ~8 weeks are projections (bookings still arriving) — see the completeness bar in the Breakdown tab.")

    st.markdown("#### Creative fatigue check — weekly CTR for one ad set")
    sets = q(f"SELECT DISTINCT campaign || ' › ' || ad_set x FROM perf_daily WHERE {w} ORDER BY 1", pw).x.tolist()
    default = next((i for i, s in enumerate(sets) if "japan_broad_all" in s), 0)
    pick = st.selectbox("Ad set", sets, index=default if sets else None)
    if pick:
        c_, a_ = pick.split(" › ")
        fw = add_metrics(q(f"SELECT date_trunc('week', date) t, {AGG} FROM perf_daily WHERE {w} AND campaign=? AND ad_set=? GROUP BY 1 ORDER BY 1",
                           pw + [c_, a_]))
        c1, c2 = st.columns(2)
        f1 = go.Figure(go.Scatter(x=fw.t, y=fw["CTR %"], mode="lines", line=dict(color=C_META, width=2), name="CTR %",
                                  hovertemplate="%{x|%d %b}: %{y:.2f}%<extra></extra>"))
        f1.update_layout(title=dict(text="CTR % (weekly)", font=dict(size=13)))
        c1.plotly_chart(fig_base(f1, 260), width="stretch", theme=None)
        f2 = go.Figure(go.Scatter(x=fw.t, y=fw["CPL"], mode="lines", line=dict(color=C_GOOGLE, width=2), name="CPL",
                                  hovertemplate="%{x|%d %b}: ₹%{y:,.0f}<extra></extra>"))
        f2.update_layout(title=dict(text="CPL ₹ (weekly)", font=dict(size=13)))
        c2.plotly_chart(fig_base(f2, 260), width="stretch", theme=None)

# ============================================================================= TAB 5: Demand & customers
with tabs[4]:
    st.markdown("#### Who books, and what they are worth — all lead sources (paid + organic + referral + affiliate + direct)")
    lw = "lead_date BETWEEN ? AND ?"
    lp = [d0, d1]
    if f_dest:
        lw += f" AND lead_destination IN ({','.join(['?']*len(f_dest))})"; lp += f_dest
    if f_plat:
        lw += f" AND platform IN ({','.join(['?']*len(f_plat))})"; lp += f_plat
    c1, c2 = st.columns(2)
    src = q(f"""SELECT platform AS source, is_paid, count(*) leads, avg(booked::INT) l2b, sum(margin_inr) margin, sum(margin_inr)/count(*) mpl
               FROM fact_lead WHERE {lw} GROUP BY 1,2 ORDER BY margin DESC""", lp)
    c1.markdown("**By lead source**")
    c1.dataframe(src, hide_index=True, width="stretch", column_config={
        "is_paid": st.column_config.CheckboxColumn("Paid media"), "l2b": st.column_config.NumberColumn("Lead→booking", format="%.2f"),
        "margin": st.column_config.NumberColumn("Margin ₹", format="₹%.0f"), "mpl": st.column_config.NumberColumn("Margin/lead ₹", format="₹%.0f")})
    c1.caption("Affiliate leads are paid per lead but their cost is not in this data, so no ROAS is shown for them.")
    dd = q(f"""SELECT lead_destination dest, count(*) leads, avg(booked::INT)*100 l2b, sum(margin_inr)/nullif(sum(booked::INT),0) mpb,
                 sum(margin_inr)/count(*) mpl, median(lag_days) FILTER (WHERE booked) lag
               FROM fact_lead WHERE {lw} GROUP BY 1 ORDER BY mpl DESC""", lp)
    c2.markdown("**By destination asked for**")
    c2.dataframe(dd, hide_index=True, width="stretch", column_config={
        "l2b": st.column_config.NumberColumn("Lead→booking %", format="%.2f"), "mpb": st.column_config.NumberColumn("Margin/booking ₹", format="₹%.0f"),
        "mpl": st.column_config.NumberColumn("Margin/lead ₹", format="₹%.0f"), "lag": st.column_config.NumberColumn("Median days to book", format="%.0f")})
    c3, c4 = st.columns(2)
    for col, dim, title in ((c3, "city", "By city"), (c4, "age_band", "By age band")):
        seg = q(f"""SELECT {dim} seg, count(*) leads, avg(booked::INT)*100 l2b, sum(margin_inr)/count(*) mpl,
                  avg(reached_connected::INT)*100 contact FROM fact_lead WHERE {lw} AND is_paid GROUP BY 1 HAVING count(*) >= 200 ORDER BY mpl DESC""", lp)
        col.markdown(f"**{title} (paid leads)**")
        col.dataframe(seg, hide_index=True, width="stretch", height=320, column_config={
            "l2b": st.column_config.NumberColumn("Lead→booking %", format="%.2f"), "mpl": st.column_config.NumberColumn("Margin/lead ₹", format="₹%.0f"),
            "contact": st.column_config.NumberColumn("Contact %", format="%.1f")})
    st.caption("So what: city, age and device barely change margin per lead (within ±15% for big cities). Destination and "
               "campaign type change it 5–10×, so budget should move between destinations and campaign types, not between audiences.")

# ============================================================================= TAB 6: Data quality log
with tabs[5]:
    st.markdown("#### Data quality log (live — every count is re-computed from the raw source on each refresh)")
    st.caption(f"Raw rows read: ad spend {info['raw_rows']['ads']:,} · leads {info['raw_rows']['leads']:,} · bookings {info['raw_rows']['bookings']:,}. "
               f"USD spend converted at ₹{FX_USD_INR:.0f}/USD. The source sheet is never edited by the pipeline; all fixes happen in SQL (pipeline/clean.sql).")
    dq = dq_log(con)
    st.dataframe(dq, hide_index=True, width="stretch", height=620, column_config={
        "Rows affected": st.column_config.NumberColumn(format="%d"), "₹ affected": st.column_config.NumberColumn(format="₹%.0f"),
        "Issue": st.column_config.TextColumn(width="large"), "Fix": st.column_config.TextColumn(width="large")})
    st.markdown("#### Clean row counts")
    cnt = q("""SELECT 'ad spend rows' t, count(*) n FROM ads_clean UNION ALL SELECT 'leads (unique)', count(*) FROM leads_clean
               UNION ALL SELECT 'leads counted (excl. test & double-submits)', count(*) FROM fact_lead
               UNION ALL SELECT 'bookings (unique)', count(*) FROM bookings_clean
               UNION ALL SELECT 'confirmed bookings', count(*) FROM bookings_clean WHERE is_confirmed""")
    st.dataframe(cnt, hide_index=True)
    st.markdown("#### How complete is each month? (share of eventual bookings already in)")
    cm = q("""SELECT strftime(date_trunc('month', lead_date), '%Y-%m') AS "Month", avg(exp_share) completeness,
              avg(exp_share) FILTER (WHERE lead_destination IN ('Japan','Europe','Maldives')) long_haul,
              avg(exp_share) FILTER (WHERE lead_destination NOT IN ('Japan','Europe','Maldives')) short_haul
              FROM fact_lead GROUP BY 1 ORDER BY 1""")
    st.dataframe(cm, hide_index=True, column_config={c: st.column_config.ProgressColumn(c.replace('_', ' ').title(), format="%.0f%%", min_value=0, max_value=1)
                                                    for c in ["completeness", "long_haul", "short_haul"]})

# ============================================================================= TAB 7: Issues & fixes
with tabs[6]:
    p = Path(__file__).parent / "docs" / "issues_and_fixes.md"
    st.markdown(p.read_text() if p.exists() else "_Issues & fixes document not found._")

# ============================================================================= TAB 8: Definitions
with tabs[7]:
    st.markdown(f"""
| Metric | Formula | Why |
|---|---|---|
| **CPL** | spend ÷ CRM leads (test leads and 24-hour double-submits removed) | Cost to get one enquiry |
| **Lead→booking %** | confirmed bookings ÷ leads | Lead quality |
| **Cost per booking** | spend ÷ confirmed bookings | |
| **ROAS on margin** | net margin ÷ spend | **The main measure.** Below 1.0× the ads cost more than they earn |
| **Projected ROAS** | (margin ÷ completeness) ÷ spend | Recent leads have not finished booking yet; completeness comes from each destination's lag curve, learned from leads at least 150 days old |
| **Margin per lead** *(own)* | projected margin ÷ leads | The break-even CPL. If CPL > margin/lead, every extra lead loses money. It ties cost and quality into one number |
| **Contact rate** *(own)* | leads reaching connected / quoted / booked ÷ leads | An early read on lead quality. Available within days, while bookings take 3–6 weeks |
| **Platform ÷ CRM leads** *(own)* | Meta/Google-reported leads ÷ CRM leads | Tracking health. A jump means leads are being lost between ad platform and CRM, or the platform is counting junk |
| **Profit after ad spend** | projected margin − spend | Ranks problems in ₹, not ratios |

**Conventions.** Margin is **net**: cancelled and refunded bookings count as ₹0. Margin is dated by the **day the lead arrived**, so it lines up with the spend that bought it.
Destination for spend is the campaign's destination; brand search is its own line. Non-paid sources (Organic, Referral, Direct, Affiliate) appear only in *Demand & customers*.
USD-billed spend is converted at ₹{FX_USD_INR:.0f}/USD. Dates are in IST.
""")
