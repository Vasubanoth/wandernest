# WanderNest take-home — submission

| # | Deliverable | Where |
|---|---|---|
| 1 | Live dashboard (view) and data source (edit) | Dashboard: `[Streamlit URL]` · Google Sheet: `[Sheet URL]` · setup steps in `README.md` |
| 2 | Data log and "Issues & fixes" page | `docs/data_log.md` and `docs/issues_and_fixes.md` (both also live in the dashboard tabs *Data quality log* and *Issues & fixes*) |
| 3 | Strategy deck (12 slides) | `[deck link / PDF]` |
| 4 | Code and SQL | https://github.com/Vasubanoth/wandernest — `pipeline/clean.sql`, `pipeline/pipeline.py`, `pipeline/export_data_log.py`, `app.py` |
| 5 | Note on tools and AI | `docs/tools_note.md` |

**Headline.** Paid media earned ₹23.97 cr of net margin on ₹11.39 cr of spend in Jan–Nov 2026 (2.10×).
- 28% of spend sits in ad sets returning under 1×.
- The Oct–Nov budget increase went mostly to the destinations that lose money.
- Meta leads reach sales only 63% of the time, against 89% for Google.

Moving ₹1.11 cr per quarter, fixing three leaks and running two tests takes next quarter's margin from ₹8.25 cr to ₹10.49 cr. That is **+27% expected**, +23% in the cautious case and +15% in the downside, all on the same ₹4.16 cr budget.

**Live-edit demo.** Edit any row in the sheet, then press *Reload data now*. KPIs, alerts, the watch list and the data-log counts all recompute. Messy input such as `FB`, `Bombay`, `₹1,234.50` or `05/03/2026 07:15 PM` is cleaned by the same SQL rules.
