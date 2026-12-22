# Tools used, including AI

**Stack**
- **Data source:** a Google Sheet holding the three raw CSVs, unchanged. Reviewers edit it.
- **Cleaning and modelling:** DuckDB SQL (`pipeline/clean.sql`), run from Python (`pipeline/pipeline.py`). Every cleaning rule is SQL that runs again on each refresh. Nothing is fixed by hand in the sheet.
- **Dashboard:** Streamlit + Plotly (`app.py`), deployed on Streamlit Community Cloud. It reads the sheet's CSV export, re-runs the SQL, and caches for 5 minutes; a "Reload data now" button forces a refresh.
- **Budget model:** pandas / NumPy. It uses a diminishing-returns response curve (margin ∝ spend^β) to set the budget moves (method in the deck appendix and forecast slide).
- **Deck:** built as slides in Claude's artifact editor; exported to PDF.

**How I used AI (Claude)**
- **Data profiling:** Claude wrote and ran profiling queries over the three files. I read the outputs and decided what counted as an error versus real behaviour. Examples: the Kerala retargeting gap was checked against CRM leads before I called it a pause, and the date format was confirmed as DD/MM because the day field goes above 12 and the month field never does.
- **Code:** Claude drafted the SQL pipeline, the data-quality checks and the Streamlit app. Each was then run end-to-end on the full data and tested headlessly across every tab and filter. Two bugs found that way were fixed.
- **Analysis:** every number in the issues page and the deck was recomputed from the cleaned data with SQL. None was taken from a model's memory. Claude also flagged where a first approach was wrong: a single booking-lag curve understated how incomplete Japan, Europe and Maldives months are, so I switched to one curve per destination.
- **Market and competitor research:** Claude ran web searches. Every market figure on the slides carries its source, and claims that came only from aggregator or coupon sites are marked "verify". I could not reach the Meta Ad Library from the AI tool, so those screenshots were added by hand.
- **Writing:** Claude drafted the data log, the issues page and the slide text; I edited them.

**Judgement calls I own** (and would change with better information): the ₹88/USD rate; counting cancelled bookings as ₹0 margin; treating same-phone enquiries within 24 hours as one lead; the β = 0.6 diminishing-returns assumption. Each one is written up in `docs/data_log.md`.
