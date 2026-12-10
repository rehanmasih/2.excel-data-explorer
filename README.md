# Excel Data Explorer

A read-only web dashboard for exploring `data/product_dataset.xlsx`: Overview, All Records (global search, category/subcategory filters,
sortable and paginated table), Subcategories, and a full record-details panel. Fully responsive (phone, tablet, laptop, desktop).

**Stack:** Python 3.12 (OOP, standard library + OpenPyXL) · HTML/CSS/Vanilla JS · Vercel. No database, no framework.

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python dev.py                      # open http://localhost:8000
python -m unittest discover -s tests -t .   # run all tests
```

## How it works
| Folder | Purpose |
|---|---|
| `backend/excel_reader.py` | `ExcelReader` – opens the workbook read-only, trims header spaces, keeps blanks as blanks |
| `backend/data_manager.py` | `DataManager` – holds records, unique categories/subcategories/products/founders |
| `backend/search_engine.py` | `SearchEngine` – partial, case-insensitive search across all columns, filters, sorting, pagination |
| `backend/dashboard_service.py` | `DashboardService` – stats, record pages, record details |
| `backend/api_router.py` | Maps URLs to service calls and HTTP status codes (used by `app.py`) |
| `app.py` | **The single Vercel entrypoint** (WSGI `app`): serves `/api/*` and the website |
| `dev.py` | Local development server (runs the same `app`) |
| `web/` | Frontend: `index.html`, `styles.css`, `api.js`, `components.js`, `app.js` |
| `data/` | The Excel workbook (read-only) |

### API (all GET, JSON)
`/api/health` · `/api/stats` · `/api/records` · `/api/record?id=` · `/api/search?q=` ·
`/api/categories` · `/api/subcategories?category=` · `/api/products` · `/api/founders`

`/api/records` accepts: `q, category, subcategory, product, founder, sort, dir (asc|desc), page, page_size (1-200)`.
A record's `id` is its **Excel row number**.

### Data handling notes
- Original values are never changed. Leading/trailing spaces are trimmed for display; blanks show as “—”.
- Category/subcategory lists group names that differ only by **case or spacing** (`Marketing ` = `Marketing`).
  Different spellings (e.g. `Sale and Leads` vs `Sales & Leads`) are **not** merged — fix them in the workbook if desired.
- “Records with Email” counts cells containing an `@` (cells saying “No contact details available.” are not counted).
- Phone numbers are shown exactly as stored in Excel; `tel:` links use the digits as stored.

## Cleaning / merging workbooks
`tools/clean_workbook.py` merges one or more workbooks, standardises obvious spelling variants
(see the maps at the top of the script), and removes duplicates (same email — or LinkedIn link when there is
no email — with the same or near-identical product name). Dropped rows are kept in the
`Removed_Duplicates` sheet of the output so nothing is lost silently.
```bash
python tools/clean_workbook.py data/product_dataset.xlsx NEWEST.xlsx OLDER.xlsx
# also keep only ONE row per founder (first row wins; later rows are logged in Removed_Duplicates):
python tools/clean_workbook.py --unique-founders data/product_dataset.xlsx NEWEST.xlsx OLDER.xlsx
```
The current workbook was built with `--unique-founders`, so every founder appears once.
`archive/` holds the original uploads (not used by the app).

## Updating the data
The deployed site is read-only. To change data: replace `data/product_dataset.xlsx`
(same name, or any single `.xlsx` in `data/`), commit, push — Vercel redeploys automatically.
Optional env vars: `EXCEL_PATH`, `EXCEL_SHEET`.

## Deploy (beginner steps)
1. **GitHub:** create a new empty repository (no README) at github.com/new, then in this folder:
   ```bash
   git remote add origin https://github.com/<your-username>/excel-data-explorer.git
   git branch -M main
   git push -u origin main
   ```
2. **Vercel:** sign in at vercel.com with GitHub → **Add New… → Project** → import the repository.
   Do **not** type anything into *Build Command*, *Install Command* or *Output Directory* — keep those boxes empty
   (the grey placeholder text is not a value). `vercel.json` already forces them to Vercel's defaults.
3. **Check:** open `https://<your-project>.vercel.app/api/health` — you should see `{"status": "ok", "records": 142, ...}`.
   Then open the home page and try a search.

## Troubleshooting deploys
- `PYTHON_ENTRYPOINT_NOT_FOUND`: the repository root must contain `app.py` exporting `app` (it does). Make sure you pushed the latest files.
- API returns a 500 “Data source problem”: `data/product_dataset.xlsx` is missing or unreadable.
- `Command "..." exited with 127` / `Leave: command not found`: a command was typed into Project Settings → Build & Development Settings. Turn those OVERRIDE switches off (empty boxes) and redeploy.
- Do not add `rewrites` or `functions` to `vercel.json` — they are not needed and can break routing.
