from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import date, datetime, timezone
from typing import Any


SCHEMA = """
CREATE TABLE IF NOT EXISTS job_runs (
    id UUID PRIMARY KEY,
    run_date DATE NOT NULL,
    status TEXT NOT NULL,
    jobs_seen INTEGER NOT NULL DEFAULT 0,
    jobs_saved INTEGER NOT NULL DEFAULT 0,
    source TEXT,
    error TEXT,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS job_runs_run_date_idx ON job_runs(run_date DESC);
CREATE TABLE IF NOT EXISTS saved_user_data (
    id UUID PRIMARY KEY,
    user_id TEXT NOT NULL,
    data_type TEXT NOT NULL CHECK (data_type IN ('profile', 'search', 'learning_plan', 'saved_jobs')),
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);
DO $$
BEGIN
    ALTER TABLE saved_user_data DROP CONSTRAINT IF EXISTS saved_user_data_data_type_check;
    ALTER TABLE saved_user_data ADD CONSTRAINT saved_user_data_data_type_check
        CHECK (data_type IN ('profile', 'search', 'learning_plan', 'saved_jobs'));
EXCEPTION WHEN others THEN NULL;
END $$;
WITH ranked AS (
    SELECT id, ROW_NUMBER() OVER (
        PARTITION BY user_id, data_type
        ORDER BY updated_at DESC, created_at DESC, id DESC
    ) AS row_number
    FROM saved_user_data
)
DELETE FROM saved_user_data AS saved
USING ranked
WHERE saved.id = ranked.id AND ranked.row_number > 1;
CREATE UNIQUE INDEX IF NOT EXISTS saved_user_data_user_type_uidx
    ON saved_user_data(user_id, data_type);
CREATE INDEX IF NOT EXISTS saved_user_data_user_type_idx ON saved_user_data(user_id, data_type, updated_at DESC);

CREATE TABLE IF NOT EXISTS funnel_events (
    event TEXT PRIMARY KEY,
    count BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS funnel_event_log (
    id UUID PRIMARY KEY,
    event TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS funnel_event_log_event_created_idx ON funnel_event_log(event, created_at DESC);

CREATE TABLE IF NOT EXISTS saved_job_items (
    user_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'saved',
    saved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, job_id)
);
CREATE INDEX IF NOT EXISTS saved_job_items_user_updated_idx ON saved_job_items(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS job_reports (
    id UUID PRIMARY KEY,
    job_id TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT 'issue',
    details TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS job_reports_job_id_idx ON job_reports(job_id, created_at DESC);
"""


class DatabaseRepository:
    """Small persistence boundary with a dependency-free local mode.

    Set DATABASE_URL (or POSTGRES_URL) to enable PostgreSQL. Without it, data
    is held in memory so CSV-only development and tests require no service.
    """

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
        self._lock = threading.RLock()
        self._runs: list[dict[str, Any]] = []
        self._saved: list[dict[str, Any]] = []
        self._funnel: dict[str, int] = {}
        self._funnel_log: list[dict[str, Any]] = []
        self._saved_job_items: dict[str, list[dict[str, Any]]] = {}
        self._job_reports: list[dict[str, Any]] = []
        self._connection_factory = None
        self._db_init_error: str | None = None
        if self.database_url:
            try:
                import psycopg
                self._connection_factory = lambda: psycopg.connect(self.database_url)
                self._ensure_schema()
            except ImportError as exc:
                raise RuntimeError("DATABASE_URL is set but psycopg is not installed") from exc
            except Exception as exc:
                # Keep read-only CSV features alive in serverless if DB is unreachable.
                self._db_init_error = str(exc)[:200]
                self._connection_factory = None

    @property
    def postgres_enabled(self) -> bool:
        return self._connection_factory is not None

    def _ensure_schema(self) -> None:
        with self._connection_factory() as connection:
            with connection.cursor() as cursor:
                cursor.execute(SCHEMA)
            connection.commit()

    def record_job_run(self, *, run_date: str, status: str, jobs_seen: int = 0,
                       jobs_saved: int = 0, source: str | None = None,
                       error: str | None = None, started_at: datetime | None = None,
                       finished_at: datetime | None = None) -> dict[str, Any]:
        record = {"id": str(uuid.uuid4()), "run_date": run_date, "status": status,
                  "jobs_seen": jobs_seen, "jobs_saved": jobs_saved, "source": source,
                  "error": error, "started_at": (started_at or datetime.now(timezone.utc)).isoformat(),
                  "finished_at": finished_at.isoformat() if finished_at else None}
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("""INSERT INTO job_runs (id, run_date, status, jobs_seen, jobs_saved, source, error, started_at, finished_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        (record["id"], run_date, status, jobs_seen, jobs_saved, source, error, record["started_at"], record["finished_at"]))
                connection.commit()
        else:
            with self._lock:
                self._runs.append(record)
        return record

    def list_job_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT id, run_date, status, jobs_seen, jobs_saved, source, error, started_at, finished_at FROM job_runs ORDER BY run_date DESC, started_at DESC LIMIT %s", (limit,))
                columns = [column.name for column in cursor.description]
                return [self._json_dates(dict(zip(columns, row))) for row in cursor.fetchall()]
        with self._lock:
            return sorted(self._runs, key=lambda item: (item["run_date"], item["started_at"], item["id"]), reverse=True)[:limit]

    def save_user_data(self, user_id: str, data_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if data_type not in {"profile", "search", "learning_plan", "saved_jobs"}:
            raise ValueError("unsupported saved data type")
        if len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) > 20 * 1024:
            raise ValueError("saved payload exceeds the 20KB limit")
        now = datetime.now(timezone.utc).isoformat()
        record = {"id": str(uuid.uuid4()), "user_id": user_id, "data_type": data_type,
                  "payload": payload, "created_at": now, "updated_at": now}
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("""INSERT INTO saved_user_data
                        (id, user_id, data_type, payload, created_at, updated_at)
                        VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                        ON CONFLICT (user_id, data_type) DO UPDATE SET
                            payload = EXCLUDED.payload,
                            updated_at = EXCLUDED.updated_at
                        RETURNING id, user_id, data_type, payload, created_at, updated_at""",
                                   (record["id"], user_id, data_type, json.dumps(payload), now, now))
                    # Keep compatibility with lightweight repository test
                    # doubles that only model execute/commit.
                    if hasattr(cursor, "fetchone"):
                        row = cursor.fetchone()
                        if row is not None:
                            record = dict(zip(("id", "user_id", "data_type", "payload", "created_at", "updated_at"), row))
                            record = self._json_dates(record)
                connection.commit()
        else:
            with self._lock:
                existing = next((item for item in self._saved
                                 if item["user_id"] == user_id and item["data_type"] == data_type), None)
                if existing is None:
                    self._saved.append(record)
                else:
                    existing.update(payload=payload, updated_at=now)
                    record = existing
        return record

    def list_user_data(self, user_id: str, data_type: str) -> list[dict[str, Any]]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT id, user_id, data_type, payload, created_at, updated_at FROM saved_user_data WHERE user_id = %s AND data_type = %s ORDER BY updated_at DESC", (user_id, data_type))
                columns = [column.name for column in cursor.description]
                return [self._json_dates(dict(zip(columns, row))) for row in cursor.fetchall()]
        with self._lock:
            return [item for item in reversed(self._saved) if item["user_id"] == user_id and item["data_type"] == data_type]

    @staticmethod
    def _json_dates(record: dict[str, Any]) -> dict[str, Any]:
        normalized: dict[str, Any] = {}
        for key, value in record.items():
            if isinstance(value, datetime):
                normalized[key] = value.isoformat()
            elif isinstance(value, date):
                normalized[key] = value.isoformat()
            elif hasattr(value, "isoformat") and key.endswith(("_at", "_date")):
                normalized[key] = value.isoformat()
            else:
                normalized[key] = value
        return normalized

    # --- funnel metrics ---
    def increment_funnel_event(self, event: str) -> None:
        event = str(event).strip().lower().replace(" ", "_")[:64]
        if not event:
            return
        now = datetime.now(timezone.utc).isoformat()
        log_id = str(uuid.uuid4())
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("""INSERT INTO funnel_events (event, count, updated_at)
                        VALUES (%s, 1, %s)
                        ON CONFLICT (event) DO UPDATE SET count = funnel_events.count + 1, updated_at = EXCLUDED.updated_at""",
                        (event, now))
                    cursor.execute("INSERT INTO funnel_event_log (id, event, created_at) VALUES (%s, %s, %s)", (log_id, event, now))
                connection.commit()
        else:
            with self._lock:
                self._funnel[event] = self._funnel.get(event, 0) + 1
                self._funnel_log.append({"id": log_id, "event": event, "created_at": now})

    def get_funnel_metrics(self) -> dict[str, int]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT event, count FROM funnel_events ORDER BY event")
                return {str(row[0]): int(row[1]) for row in cursor.fetchall()}
        with self._lock:
            return dict(self._funnel)

    # --- saved job items ---
    def upsert_saved_jobs(self, user_id: str, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        normalized = []
        for job in jobs[:200]:
            job_id = str(job.get("job_id") or job.get("id") or "").strip()[:128]
            if not job_id:
                continue
            item = {**job, "job_id": job_id}
            status = str(item.get("status") or "saved")[:32]
            normalized.append({"user_id": user_id, "job_id": job_id, "payload": item, "status": status, "saved_at": item.get("saved_at") or now, "updated_at": now})
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM saved_job_items WHERE user_id = %s", (user_id,))
                    for item in normalized:
                        cursor.execute("""INSERT INTO saved_job_items (user_id, job_id, payload, status, saved_at, updated_at)
                            VALUES (%s, %s, %s::jsonb, %s, %s, %s)
                            ON CONFLICT (user_id, job_id) DO UPDATE SET payload=EXCLUDED.payload, status=EXCLUDED.status, updated_at=EXCLUDED.updated_at""",
                            (user_id, item["job_id"], json.dumps(item["payload"]), item["status"], item["saved_at"], now))
                connection.commit()
        else:
            with self._lock:
                self._saved_job_items[user_id] = normalized
        return [i["payload"] for i in normalized]

    def list_saved_job_items(self, user_id: str) -> list[dict[str, Any]]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT payload, updated_at FROM saved_job_items WHERE user_id = %s ORDER BY updated_at DESC LIMIT 200", (user_id,))
                rows = []
                for row in cursor.fetchall():
                    payload = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                    rows.append(self._json_dates(payload))
                return rows
        with self._lock:
            return [dict(i["payload"]) for i in self._saved_job_items.get(user_id, [])]

    def patch_saved_job_item(self, user_id: str, job_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc).isoformat()
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT payload FROM saved_job_items WHERE user_id = %s AND job_id = %s", (user_id, str(job_id)))
                    row = cursor.fetchone()
                    if not row:
                        return None
                    payload = row[0] if isinstance(row[0], dict) else json.loads(row[0])
                    payload.update({k: v for k, v in patch.items() if k in {"status","applied_at","notes","deadline","reminder_at","timeline","title","company","location","source_url","source"}})
                    status = str(payload.get("status") or "saved")[:32]
                    cursor.execute("UPDATE saved_job_items SET payload=%s::jsonb, status=%s, updated_at=%s WHERE user_id=%s AND job_id=%s", (json.dumps(payload), status, now, user_id, str(job_id)))
                connection.commit()
            return self._json_dates(payload)
        with self._lock:
            items = self._saved_job_items.get(user_id, [])
            for item in items:
                if str(item["job_id"]) == str(job_id):
                    item["payload"].update({k: v for k, v in patch.items() if k in {"status","applied_at","notes","deadline","reminder_at","timeline","title","company","location","source_url","source"}})
                    item["status"] = str(item["payload"].get("status") or "saved")[:32]
                    item["updated_at"] = now
                    return dict(item["payload"])
        return None

    def delete_saved_job_item(self, user_id: str, job_id: str) -> bool:
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM saved_job_items WHERE user_id = %s AND job_id = %s", (user_id, str(job_id)))
                    deleted = cursor.rowcount > 0 if cursor.rowcount is not None else True
                connection.commit()
            return deleted
        with self._lock:
            items = self._saved_job_items.get(user_id, [])
            new_items = [i for i in items if str(i["job_id"]) != str(job_id)]
            self._saved_job_items[user_id] = new_items
            return len(new_items) != len(items)

    # --- job reports ---
    def record_job_report(self, job_id: str, reason: str = "issue", details: str | None = None) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        record = {"id": str(uuid.uuid4()), "job_id": str(job_id)[:128], "reason": str(reason)[:64], "details": (str(details)[:500] if details else None), "created_at": now}
        if self.postgres_enabled:
            with self._connection_factory() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("INSERT INTO job_reports (id, job_id, reason, details, created_at) VALUES (%s, %s, %s, %s, %s)",
                        (record["id"], record["job_id"], record["reason"], record["details"], now))
                connection.commit()
        else:
            with self._lock:
                self._job_reports.append(record)
        return record

    def list_job_reports(self, job_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                if job_id:
                    cursor.execute("SELECT id, job_id, reason, details, created_at FROM job_reports WHERE job_id = %s ORDER BY created_at DESC LIMIT %s", (str(job_id), limit))
                else:
                    cursor.execute("SELECT id, job_id, reason, details, created_at FROM job_reports ORDER BY created_at DESC LIMIT %s", (limit,))
                return [self._json_dates(dict(zip(["id","job_id","reason","details","created_at"], row))) for row in cursor.fetchall()]
        with self._lock:
            rows = self._job_reports
            if job_id:
                rows = [r for r in rows if r["job_id"] == str(job_id)]
            return list(reversed(rows))[:limit]

    def get_job_report_counts(self) -> dict[str, int]:
        if self.postgres_enabled:
            with self._connection_factory() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT job_id, COUNT(*) FROM job_reports GROUP BY job_id")
                return {str(r[0]): int(r[1]) for r in cursor.fetchall()}
        with self._lock:
            counts: dict[str, int] = {}
            for r in self._job_reports:
                k = str(r.get("job_id", ""))
                counts[k] = counts.get(k, 0) + 1
            return counts

    def migrate_legacy_saved_jobs(self, user_id: str) -> list[dict[str, Any]]:
        items = self.list_saved_job_items(user_id)
        if items:
            return items
        legacy = self.list_user_data(user_id, "saved_jobs")
        if not legacy:
            return []
        payload = legacy[0].get("payload") or {}
        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            return []
        clean = [j for j in jobs if isinstance(j, dict)]
        if not clean:
            return []
        return self.upsert_saved_jobs(user_id, clean)

    def get_funnel_report(self, days: int = 30) -> dict[str, Any]:
        days = max(1, min(int(days), 365))
        counts = self.get_funnel_metrics()
        timeline: dict[str, dict[str, int]] = {}
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        if self.postgres_enabled:
            try:
                with self._connection_factory() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT event, created_at FROM funnel_event_log WHERE created_at >= %s ORDER BY created_at DESC LIMIT 5000", (cutoff.isoformat(),))
                    for event, created_at in cursor.fetchall():
                        day = str(created_at)[:10]
                        timeline.setdefault(day, {})
                        timeline[day][str(event)] = timeline[day].get(str(event), 0) + 1
            except Exception:
                pass
        else:
            with self._lock:
                for row in self._funnel_log:
                    ts = str(row.get("created_at", ""))
                    try:
                        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                    except Exception:
                        continue
                    if dt < cutoff:
                        continue
                    day = ts[:10]
                    timeline.setdefault(day, {})
                    ev = str(row.get("event", ""))
                    timeline[day][ev] = timeline[day].get(ev, 0) + 1
        ordered_days = sorted(timeline.keys(), reverse=True)
        return {"counts": counts, "days": days, "timeline": [{"day": d, "events": timeline[d]} for d in ordered_days[:days]]}


_repository = DatabaseRepository()


def get_repository() -> DatabaseRepository:
    return _repository
