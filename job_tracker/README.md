# JobTracker: job search and application tracker

A full-stack project: Flask REST API, PostgreSQL (or SQLite), and a browser dashboard.
Find jobs, apply, and track every application with analytics and follow-up reminders.

**Live demo:** _add your URL here after deploying (see "Deploy" below)_

## Features
- **Jobs from three sources**: Adzuna (live, needs a free key), public Greenhouse company boards (live, no key), or built-in sample jobs as a fallback
- **Apply directly** to the sample companies (PDF resume stored in the database, emailed to an inbox), or **apply on the employer's site** and answer a **"Did you apply?"** prompt when you come back, which adds it to your tracker
- Register with a 6-digit email code (the password is only set once the code is verified), strong-password rules, disposable and dead-domain email blocking
- **Delete your account** at any time: applications, resumes and phone numbers are erased
- Track applications: add, edit, delete, search, filter, sort, paginate
- Dashboard: totals, response rate, status chart, applications per week, a follow-up list after 7 days
- **Skills-based job matching**: rank catalogue jobs by profile skills, show a transparent match percentage, and list matched/missing keywords
- Download your own submitted resumes from the tracker (owner-only)

## Security
| Risk | What the app does |
|---|---|
| Password guessing | Rate limit on login (10/min, 100/day per IP, Flask-Limiter) **and** an account lockout after 5 wrong passwords for 15 minutes (the lock is checked before the password, so a locked account cannot be probed) |
| Account pre-hijacking | An unverified sign-up has no usable password; the password is chosen in the same request that presents the emailed code, so nobody else can plant one. Re-registering an unverified address has a 30-second cooldown |
| Code guessing | 5 tries per code, 30-second resend cooldown, hourly caps on register, verify and resend |
| Stolen session through XSS | The session is an **httpOnly, SameSite=Lax cookie**, so JavaScript cannot read it. Nothing secret is in localStorage. All server text is rendered with `textContent` (no `innerHTML`), and a Content-Security-Policy blocks inline scripts |
| CSRF | Double-submit CSRF token (`X-CSRF-TOKEN`) on every write made with the cookie. API clients using `Authorization: Bearer` are unaffected |
| Cross-user access | Every query filters by `user_id`, including resume downloads |
| Weak production config | `APP_ENV=production` refuses to boot with default secrets or non-secure cookies |
| Headers | HSTS (when `COOKIE_SECURE=true`), `nosniff`, `X-Frame-Options: DENY`, no-store on JSON |

## Architecture notes
- **Schema** is managed by Alembic through Flask-Migrate (`migrations/`). Nothing creates or alters tables at startup.
- **No state in the web process**: resumes live in the database, the job cache and rate-limit counters use Redis when `REDIS_URL` is set (memory otherwise), so you can run many servers or restart containers freely.
- **Frontend** is plain ES modules (`app/static/js/`: `api`, `auth`, `jobs`, `tracker`, `views`, `state`, `util`) plus `css/app.css`. No build step.
- `/health` is a liveness probe, `/ready` also checks the database.

## Run locally (no Docker)
```bash
python3 -m venv venv && source venv/bin/activate      # Windows: py -m venv venv; .\venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                                  # Windows: Copy-Item .env.example .env
python run.py                                         # upgrades the database, loads sample jobs, starts on :5000
```
Open http://127.0.0.1:5000/. With no email provider configured (development only) the sign-up code is printed in the terminal. Sample jobs are loaded automatically in development.

> **Upgrading an older checkout?** The previous version created tables implicitly. Delete the old `instance/job_tracker.db` once; migrations create the schema from scratch.

## Run the full stack with Docker (PostgreSQL + Redis)
```bash
cp .env.example .env        # set SECRET_KEY and JWT_SECRET_KEY to long random values
docker compose up --build   # then open http://localhost:8000
```
Data lives in the `pgdata` volume and survives restarts. The container runs `flask db upgrade` and `flask seed` before starting gunicorn. If you run several replicas, run the migration as a one-off step instead of in every container.

## Live jobs
- **Greenhouse (no key):** set `GREENHOUSE_BOARDS=token1,token2` in `.env`. A token is the last part of a company's `boards.greenhouse.io/<token>` careers URL.
- **Adzuna:** register free at https://developer.adzuna.com and set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Adzuna wins if both are configured.
- Neither set, or the source is down: the app falls back to sample jobs with a notice. API keys never reach the browser, and results are cached for 10 minutes.
- Check the live parsing against real responses with `pytest tests/live_checks.py -m live` (see the file for the variables it needs).

## Deploy
See **DEPLOY.md** for the step-by-step Render guide. In short, production needs: `APP_ENV=production`, `COOKIE_SECURE=true`, `PROXY_HOPS=1`, strong `SECRET_KEY` and `JWT_SECRET_KEY`, a PostgreSQL `DATABASE_URL`, `REDIS_URL`, and an email provider (`RESEND_API_KEY` + `EMAIL_FROM`, or `SMTP_HOST`). The app **refuses to start** in production if any of these is missing or unsafe. Fictional sample jobs are **off** in production (`SEED_SAMPLE_JOBS=true` turns them on for a clearly labelled demo).

## Tests
```bash
pytest                          # unit and API tests (in-memory SQLite, no network)
pytest tests/e2e                # one real-browser journey; first run: playwright install chromium
pytest tests/live_checks.py -m live   # optional: real Adzuna / Greenhouse responses
```
CI (`.github/workflows/ci.yml`) runs four jobs: unit tests, the same suite plus migrations up and down against real PostgreSQL and Redis, the Playwright journey, and a Docker Compose boot check.

## API summary
| Method | Endpoint | Description |
|---|---|---|
| POST | /api/auth/register, /verify, /resend | Create account; confirm email code (verify takes `email`, `code`, `password`) |
| DELETE | /api/auth/account | Delete your account and all stored data (JSON: `password`) |
| POST | /api/auth/login | Sign in (sets the session cookie, also returns a JWT for API clients) |
| GET | /api/auth/me | Who am I |
| POST | /api/auth/logout | Clear the session cookie |
| GET | /api/jobs | Search jobs (public): `what`, `where`, `type`, `page` |
| POST | /api/jobs/match | Rank available catalogue jobs against submitted skills (JSON: `skills`) |
| POST | /api/jobs/<id>/apply | Apply directly (multipart: name, phone, PDF resume) |
| GET | /api/jobs/submissions/<id>/resume | Download your submitted resume |
| GET / POST | /api/applications | List (`search`, `status`, `sort`, `order`, `page`) / add |
| GET / PUT / DELETE | /api/applications/<id> | Read, update, delete |
| GET | /api/applications/stats | Totals, response rate, weekly counts, follow-ups |

## Project structure
```
app/__init__.py            app factory, security headers, health checks, `flask seed`
app/config.py              settings and the production safety check
app/models.py              User, Application, Job, Submission, EmailCode
app/routes/                auth (lockout, cookies), jobs (apply, resumes), applications (CRUD, stats)
app/services/              adzuna, greenhouse, cache (Redis or memory), mailer (Resend API or SMTP), email_check
app/static/                index.html, css/app.css, js/*.js (ES modules)
migrations/                Alembic migrations (0001 is the full schema)
tests/                     API, security, job-source and migration tests; e2e/ for Playwright
Dockerfile, docker-compose.yml, render.yaml, .github/workflows/ci.yml
```

## Known limits
- Skills matching is an explainable whole-word keyword-overlap baseline (over live Greenhouse/Adzuna results when configured, otherwise the sample catalogue); it is not an AI model and does not parse uploaded PDFs.
- Direct application email needs an email provider and `APPLICATIONS_INBOX`; without them the application is still saved.
- The sample companies are fictional. Live employers' applications finish on their own sites, because no public API lets a third-party app submit them.
- Chart.js 4.4.1 is bundled under `app/static/vendor/` (MIT licence included), so the app needs no CDN.
