# WanderNest take-home — submission

| # | Deliverable | Where |
|---|---|---|
| 1 | Live dashboard (view) and data source (edit) | Dashboard: https://wandernest-glbzf9phevjhpmvc38qthf.streamlit.app/ · raw data in Google Sheets (edit a cell, then press *Reload data now*): [ad spend](https://docs.google.com/spreadsheets/d/1AXmWsAjF19J6pyoloINR1cy6_j61MLh1TGlKNvA_D8U/edit#gid=1383328487) · [leads](https://docs.google.com/spreadsheets/d/1pN38l8b9lDJyh-HXhP7ckYFSKM899ZmoVP7CmLd46dg/edit#gid=465012999) · [bookings](https://docs.google.com/spreadsheets/d/1zNjre0cGTjseasxbbKi7RwJ0ijCvvzCXD9Heyt8VkjI/edit#gid=941859759) · setup steps in `README.md` |
| 2 | Data log and "Issues & fixes" page | `docs/data_log.md` and `docs/issues_and_fixes.md` (both also live in the dashboard tabs *Data quality log* and *Issues & fixes*) |
| 3 | Strategy deck (12 slides) | `WanderNest_deck.pdf` (attached to the email); slide source in `deck_src/` |
| 4 | Code and SQL | https://github.com/Vasubanoth/wandernest — `pipeline/clean.sql`, `pipeline/pipeline.py`, `pipeline/export_data_log.py`, `app.py` |
| 5 | Note on tools and AI | `docs/tools_note.md` |

**Headline.** Paid media earned ₹23.97 cr of net margin on ₹11.39 cr of spend in Jan–Nov 2026 (2.10×).
- 28% of spend sits in ad sets returning under 1×.
- The Oct–Nov budget increase went mostly to the destinations that lose money.
- Meta leads reach sales only 63% of the time, against 89% for Google.

Moving ₹1.11 cr per quarter, fixing three leaks and running two tests takes next quarter's margin from ₹8.25 cr to ₹10.49 cr. That is **+27% expected**, +23% in the cautious case and +15% in the downside, all on the same ₹4.16 cr budget.

**Live-edit demo.** Edit any row in the sheet, then press *Reload data now*. KPIs, alerts, the watch list and the data-log counts all recompute. Messy input such as `FB`, `Bombay`, `₹1,234.50` or `05/03/2026 07:15 PM` is cleaned by the same SQL rules.
