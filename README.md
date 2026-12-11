# Excel Data Explorer

A responsive web dashboard for exploring `data/product_dataset.xlsx` — with **sign-in, user roles, record editing
(including Stage) and comments**.

**Stack:** Python 3.12 (OOP, standard library + OpenPyXL) · HTML/CSS/Vanilla JS · Vercel. No framework, no SQL.

## Features
- **Overview**, **All Records** (global search, category/subcategory filters, sortable + paginated table), **Subcategories**, record details panel.
- **Edit** any field of a record, **update Stage**, and add **comments** (on the whole record or a specific column such as Stage).
- **Login** with username + password. **Users page** (admins): create users, change roles, reset passwords, disable/enable accounts.
- Changes are shown with an *Edited* tag and the original Excel value; the Excel file itself is **never modified**.

## Roles
| Role | View | Edit records / Stage | Comment | Manage users |
|---|:-:|:-:|:-:|:-:|
| Admin | ✔ | ✔ | ✔ | ✔ |
| Editor | ✔ | ✔ | ✔ | – |
| Viewer | ✔ | – | – | – |

## First sign-in
On the very first start an administrator is created:

| Username | Password |
|---|---|
| `admin` | `Admin@12345` |

You are **forced to choose a new password immediately** after signing in. To use your own username/password from the start,
set the environment variables `ADMIN_USERNAME` and `ADMIN_PASSWORD` (≥ 8 characters) *before the first start*.
New users created by an admin also must change their temporary password at first sign-in.

## Where do edits, comments and users live? (important)
Excel stays the original data. Everything people change is saved in a small separate store and layered on top:

| Where it runs | Storage | Permanent? |
|---|---|---|
| Your computer (`python dev.py`) | `storage/store.json` | ✔ yes |
| **Vercel + Upstash Redis connected** | Redis (via REST) | ✔ **yes — recommended** |
| Vercel without Redis | `/tmp` (temporary) | ✘ no — lost on restarts/redeploys. The app works, and admins see a warning banner. |

### Connect permanent storage on Vercel (2 minutes, free tier available)
1. Vercel dashboard → your project → **Storage** tab → **Create Database** → choose **Upstash → Redis** → create → **Connect to Project**.
2. Vercel adds `KV_REST_API_URL` and `KV_REST_API_TOKEN` automatically (the app also accepts `UPSTASH_REDIS_REST_URL/TOKEN`).
3. **Redeploy** (Deployments → ⋯ → Redeploy). The warning banner disappears for admins.

### Environment variables (Project → Settings → Environment Variables) — all optional
| Name | Purpose |
|---|---|
| `SECRET_KEY` | Signs login cookies. Recommended: any long random text. If missing, a random key is generated and kept in storage. |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | First administrator (used only when no users exist yet). |
| `EXCEL_PATH`, `EXCEL_SHEET` | Use a different workbook / sheet. |
| `STORE_DIR` | Folder for the file store (local use). |

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python dev.py                      # open http://localhost:8000
python -m unittest discover -s tests -t .
```

## Deploy on Vercel (beginner steps)
1. **GitHub:** push this project (`git push origin main`).
2. **Vercel:** *Add New… → Project* → import the repository → **Deploy**.
   Do **not** type anything into *Build Command*, *Install Command* or *Output Directory* — keep those boxes empty
   (the grey placeholder text is not a value). `vercel.json` already forces them to Vercel's defaults.
3. **Check:** open `https://<your-project>.vercel.app/api/health` → `{"status": "ok", "records": 129, ...}`, then open the site and sign in.
4. Connect Redis (see above) so edits, comments and users are kept permanently.

## How it works
| File | Purpose |
|---|---|
| `app.py` | **The single Vercel entrypoint** (WSGI `app`): serves `/api/*` and the website |
| `dev.py` | Local development server (same `app`) |
| `web/` | Frontend: `index.html`, `styles.css`, `api.js`, `components.js`, `auth.js`, `app.js` |
| `backend/excel_reader.py` | `ExcelReader` – reads the workbook read-only |
| `backend/data_manager.py`, `search_engine.py`, `dashboard_service.py` | Records, search/filter/sort/paginate, statistics |
| `backend/workspace.py` | `Workspace` – Excel records + saved edits + comments (validation lives here) |
| `backend/users.py`, `security.py` | Accounts, roles, lockout, PBKDF2 password hashing, signed session tokens |
| `backend/storage.py` | `FileStore` and `RedisStore` (Upstash REST, standard library only) |
| `backend/api_router.py` | Every API route, authentication and permission checks |

### API (JSON; everything except `health` and sign-in needs a session cookie)
`POST /api/auth/login` · `POST /api/auth/logout` · `GET /api/auth/me` · `POST /api/auth/password` ·
`GET /api/stats|records|record|search|categories|subcategories` · `PATCH /api/record?id=` ·
`GET|POST|DELETE /api/comments` · `GET|POST|PATCH /api/users` · `GET /api/health`

### Security notes
Passwords are hashed (PBKDF2-SHA256, salted) and never returned by the API. Sessions are signed, HTTP-only, `SameSite=Lax`
(and `Secure` on HTTPS) cookies that expire after 8 hours and stop working when the password changes or the account is disabled.
Five wrong passwords lock an account for 15 minutes. Write requests must be JSON from the same site. API responses are never cached.
All text shown in the page is HTML-escaped.

## Cleaning / merging workbooks
`tools/clean_workbook.py` merges workbooks, standardises spellings and removes duplicates (`--unique-founders` keeps one row per founder).
Removed rows are kept in the `Removed_Duplicates` sheet of its output. `archive/` holds original uploads (not used by the app).

## Troubleshooting
- `PYTHON_ENTRYPOINT_NOT_FOUND`: `app.py` must be in the repository root and export `app` (it does) — make sure the latest files were pushed.
- `Command "..." exited with 127` / `Leave: command not found`: text was typed into Project Settings → Build & Development Settings. Clear those boxes and redeploy.
- “Temporary storage” banner: connect Upstash Redis (above).
- Locked out as admin: set `ADMIN_USERNAME`/`ADMIN_PASSWORD` and clear the stored users (delete `storage/store.json` locally, or the `xde:users` key in Redis).
- Do not add `rewrites` or `functions` to `vercel.json` — they are not needed.
