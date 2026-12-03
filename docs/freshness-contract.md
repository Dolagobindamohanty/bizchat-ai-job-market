# Freshness contract

BizChat separates **current discovery** from **historical analysis**. Freshness is computed from `posted_date` relative to a reference date (`BIZCHAT_AS_OF_DATE` if set, otherwise server today) and `BIZCHAT_FRESHNESS_DAYS` (default 30).

## Statuses
- `current`: `age_days <= BIZCHAT_FRESHNESS_DAYS`
- `stale`: posted date present but older than cutoff
- `unknown`: missing/unparseable posted date

## Endpoint defaults

| Endpoint | Default | Rationale |
|---|---:|---|
| `GET /api/jobs` and filter-dependent analytics (`/api/overview`, `/api/skills`, `/api/locations`, `/api/salaries`, `/api/analytics/*`, `/api/recommendations`) | `include_stale=false` | Public discovery should show current postings by default. |
| `GET/POST /api/search/semantic` | `include_stale=false` | Search results should default to current postings. |
| `POST /api/alerts/preview` | `include_stale=false` | Alert previews should reflect current matches by default. |
| `POST /api/chat/query` | `include_stale=false` | Chat answers should default to current dataset view. |
| `GET /api/jobs/bengaluru`, `GET /api/jobs/ai` | `include_stale=false` | JobMatch discovery is current-only by default. |
| `GET /api/trends/forecast` | `include_stale=true` | Trends are historical; stale postings remain useful for baselines. |
| `GET /api/data-quality` | reports all rows | Quality metadata describes the full dataset and freshness counts. |

Clients can opt into older/unknown listings with `include_stale=true` where supported.
