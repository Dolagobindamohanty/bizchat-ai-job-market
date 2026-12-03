# BizChat Production Setup

This guide covers source links, PostgreSQL history, scheduled collection hooks, profile-aware recommendations, and Supabase authentication.

## Render environment

Set these on the Render Web Service:

```text
DATABASE_URL=postgresql://...
SUPABASE_JWT_SECRET=...
SUPABASE_JWT_AUDIENCE=authenticated
```

`DATABASE_URL` enables PostgreSQL persistence. Without it, the API uses an in-memory repository for local development and tests.

`SUPABASE_JWT_SECRET` protects saved profiles, searches, and learning plans with bearer-token verification. Without it, local anonymous mode is enabled; do not use that mode for production user data.

Run `database/schema.sql` against PostgreSQL before first use. The repository also creates its small persistence tables defensively at startup.

## Supabase Auth

Create a Supabase project, enable Email OTP or Email/Password, and allow this redirect URL:

```text
https://bizchat-ai-job-market.vercel.app/
```

The current Supabase project URL is:

```text
https://onbovypondmukhzheyhx.supabase.co
```

In Supabase **Authentication → URL Configuration**, add this exact redirect URL:

```text
https://bizchat-ai-job-market.vercel.app/
```

Magic links intentionally return to the deployed Vercel app instead of `localhost`, so they continue to work after the local Python server is stopped. Use the newest email link; old or already-used links expire.

Run `database/schema.sql` followed by `database/supabase-rls.sql` in the Supabase SQL Editor before enabling saved workspace data. The RLS script is intentionally fail-closed for the job tables and allows authenticated users to access only their own saved records.

Configure the static frontend before `app.js` loads:

```html
<script>
  window.BIZCHAT_SUPABASE_URL = 'https://YOUR_PROJECT.supabase.co';
  window.BIZCHAT_SUPABASE_ANON_KEY = 'YOUR_PUBLIC_ANON_KEY';
</script>
```

`frontend/config.js` loads the project URL and a blank public key placeholder. Add the Supabase publishable/anon key there before deployment, or provide it through the static hosting configuration. `frontend/index.html` lazy-loads the pinned Supabase browser client from its public CDN. Never put a Supabase service-role key in the frontend. The avatar becomes a magic-link sign-in/sign-out control, and authenticated users can save searches and learning plans directly through Supabase PostgREST with RLS.

## Job source links

Every job API item includes `source_url`. The frontend renders it as a secure external link. Real ingestion must provide the original listing URL and use only permitted sources.

## PostgreSQL job history

`job_runs` records collection status, date, source, counts, and errors. `saved_user_data` stores profile, search, and learning-plan JSON by user. Extend the schema with normalized `jobs`, `skills`, and `job_skills` ingestion writers when moving beyond the current CSV serving path.

## Scheduled collection

`collector/scheduled.py` provides the scheduler boundary. It accepts an already-authorized collector and records a run without invoking collectors during API requests.

Use a Render Cron Job, GitHub Actions, or another scheduler to call a permitted adapter. The current daily workflow validates the CSV contract only; it intentionally does not scrape restricted portals or require secrets.

Required adapter flow:

```text
authorized API/export → normalize → validate → deduplicate → persist → record job run
```

## Recommendation profile

The recommendation endpoint accepts `current_skills`, `target_role`, `years_experience`, and `desired_salary_lpa`. It combines demand and salary fit and returns a score and explanation. The Learn next view exposes these inputs and displays skill gaps.

## Production hardening

Set these environment variables in production:

```text
CORS_ALLOWED_ORIGINS=https://bizchat-ai-job-market.vercel.app
TRUSTED_PROXY_IPS=<render-or-proxy-ip-list>
BIZCHAT_FRESHNESS_DAYS=30
BIZCHAT_AS_OF_DATE=   # optional ISO date for deterministic freshness/testing
```

- `CORS_ALLOWED_ORIGINS`: comma-separated exact origins. When unset, the API falls back to the Vercel project/localhost regex for local development.
- `TRUSTED_PROXY_IPS`: comma-separated proxy IPs trusted for `X-Forwarded-For` in rate limiting.
- `BIZCHAT_AS_OF_DATE`: optional reference date (`YYYY-MM-DD`) for deterministic freshness calculations in tests or reproducible runs.

## Monitoring

- Alert when `/api/health` or `/api/validation` fails, or when `deployment_safe` is false.
- Alert on stale snapshots: check `freshness_counts`, `latest_collected_at`, and data-quality timestamps.
- Track frontend fallback-to-sample mode (data-status/banner) via client telemetry or uptime checks against `/api/jobs`.
- Alert on collector/job-run failures (`/api/job-history` for admins; `job_runs` table).
- Keep `.env` gitignored; never commit service-role keys or provider secrets.

## Deployment checks

```powershell
Invoke-RestMethod "https://bizchat-ai-job-market.onrender.com/api/health"
Invoke-RestMethod "https://bizchat-ai-job-market.onrender.com/api/validation"
Invoke-RestMethod "https://bizchat-ai-job-market.onrender.com/api/data-quality"
```

The Vercel site remains browseable without Supabase; saving is disabled with an explicit message instead of failing silently.
