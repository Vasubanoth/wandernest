# WanderNest — live marketing dashboard

```
Google Sheet (raw, editable)  ──CSV export on refresh──▶  pipeline/clean.sql (DuckDB)  ──▶  app.py (Streamlit)
```

* The sheet holds the three raw files unchanged. Nobody cleans the sheet by hand.
* Every refresh re-reads the sheet and re-runs all cleaning in SQL (`pipeline/clean.sql`), then re-computes the data-quality log (`pipeline/pipeline.py → DQ_CHECKS`).
* The cache lasts 5 minutes. The **🔄 Reload data now** button in the sidebar forces an immediate re-read.
* A row added or edited in the sheet therefore shows up in the dashboard and in the data log, with no rebuild.

## Files
| Path | What it does |
|---|---|
| `pipeline/clean.sql` | All cleaning and modelling: mapping tables, typed and deduplicated tables, lead/booking fact, daily performance mart, per-destination booking-lag curves |
| `pipeline/pipeline.py` | Loads the sheet or CSVs as text, runs the SQL, and holds the live data-quality checks. `python pipeline/pipeline.py` prints the log |
| `app.py` | The dashboard (8 tabs) |
| `docs/` | Issues & fixes, data log (regenerate with `python pipeline/export_data_log.py`), tools note |
| `deck_src/` | Source of the 12-slide strategy deck |
| `SUBMISSION.md` | Index of all deliverables |

## Run locally
```bash
uv venv .venv && uv pip install -r requirements.txt     # or: python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py
```
With no `secrets.toml`, the app reads the local CSVs in `../Growth_Associate_Assignment/Growth_Associate_Assignment/data/`. You can override this with `WN_DATA_DIR=/path/to/csvs`.

## Set up the Google Sheet (one time, about 10 minutes)
1. Create a new Google Sheet named `WanderNest raw data` with three tabs: `ad_spend_daily`, `leads`, `bookings`.
2. **Before importing**, select all cells in each tab and set **Format → Number → Plain text**. This stops Sheets from re-formatting dates and numbers.
3. In each tab, use **File → Import → Upload** with the matching CSV. Choose *Replace current sheet* and **untick "Convert text to numbers, dates and formulas"**.
   (`leads.csv` is 43 MB, about 4M cells, which is under the 10M-cell limit. The upload takes a minute or two.)
4. Click **Share**, then set *General access: Anyone with the link → Viewer*. Add the reviewers as **Editors**.
5. Copy the sheet ID from the URL, plus each tab's `gid=` number, into `.streamlit/secrets.toml` (see `secrets.toml.example`).
   Three separate spreadsheets (one per table) also work: set `sheet_id_ads`, `sheet_id_leads` and `sheet_id_bookings` instead of one `sheet_id`.

**Note:** a Sheets import trims trailing spaces and rewrites `1520.0` as `1520`. The values are the same, so the cleaned numbers do not change. Only check A2 (trailing spaces) reads lower than it does on the original CSVs.

## Deploy (Streamlit Community Cloud, free)
1. Push this `wandernest/` folder to a GitHub repo. `secrets.toml` is git-ignored.
2. On share.streamlit.io choose **New app**, pick the repo, and set the main file to `app.py`.
3. Under **Advanced settings → Secrets**, paste the contents of your `secrets.toml`.
4. Deploy. Share the app URL (view access) and the Sheet URL (edit access).

## Live-edit demo for the final round
* Change a `spend` value in `ad_spend_daily`, or add a lead and a booking for an existing campaign. Then click **Reload data now**: KPIs, ROAS and the watch list move.
* Type a messy value, for example platform `FB`, city `Bombay`, spend `₹1,234.50` or a date `05/03/2026 07:15 PM`. The cleaning maps it, and the relevant data-log row count goes up by one.
