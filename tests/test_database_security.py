"""Repository regression and STATIC SQL checks (not live Postgres/RLS tests)."""

from pathlib import Path

from database.repository import DatabaseRepository


def test_save_commits_before_connection_closes():
    events = []

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            events.append("cursor_closed")

        def execute(self, sql, params):
            assert "INSERT INTO saved_user_data" in sql
            assert params[1] == "verified-user"
            events.append("insert")

    class Connection:
        def __enter__(self):
            self.closed = False
            return self

        def __exit__(self, *args):
            self.closed = True
            events.append("connection_closed")

        def cursor(self):
            return Cursor()

        def commit(self):
            assert not self.closed
            events.append("commit")

    repo = DatabaseRepository.__new__(DatabaseRepository)
    repo._connection_factory = Connection
    saved = repo.save_user_data("verified-user", "profile", {"role": "Engineer"})
    assert saved["user_id"] == "verified-user"
    assert events == ["insert", "cursor_closed", "commit", "connection_closed"]


def test_supabase_rls_migration_static_policy_checks():
    """STATIC: inspect migration text; does not establish live RLS enforcement."""
    sql = (Path(__file__).resolve().parents[1] / "database" / "supabase-rls.sql").read_text()
    normalized = " ".join(sql.lower().split())
    for table in ("saved_user_data", "jobs", "skills", "job_skills", "job_runs"):
        assert f"alter table public.{table} enable row level security;" in normalized
    assert "using (user_id = auth.uid()::text)" in normalized
    assert "with check (user_id = auth.uid()::text)" in normalized
    assert "for all to authenticated" in normalized
    assert "grant select, insert, update, delete on table public.saved_user_data to authenticated" in normalized
    assert "alter column id set default gen_random_uuid()" in normalized
    assert "alter table public.job_runs alter column id set default gen_random_uuid()" in normalized
    assert "alter column started_at set default now()" in normalized
    for column in ("created_at", "updated_at"):
        assert f"alter column {column} set default now()" in normalized
    assert "drop policy %i on public.%i" in normalized
    assert normalized.count("create policy ") == 1
    assert "from public, anon, authenticated" in normalized


def test_memory_saved_data_is_an_upsert_per_user_and_type():
    repo = DatabaseRepository()
    first = repo.save_user_data("user-1", "profile", {"role": "Engineer"})
    second = repo.save_user_data("user-1", "profile", {"role": "Manager"})

    assert second["id"] == first["id"]
    assert repo.list_user_data("user-1", "profile") == [second]


def test_saved_data_schema_enforces_one_row_per_user_and_type():
    schema = (Path(__file__).resolve().parents[1] / "database" / "schema.sql").read_text()
    normalized = " ".join(schema.lower().split())
    assert "create unique index if not exists saved_user_data_user_type_uidx" in normalized
    assert "partition by user_id, data_type" in normalized
    assert "row_number > 1" in normalized


def test_repository_keeps_the_20kb_utf8_payload_cap():
    repo = DatabaseRepository()
    try:
        repo.save_user_data("user-1", "search", {"value": "é" * 11000})
    except ValueError as exc:
        assert "20KB" in str(exc)
    else:
        raise AssertionError("oversized UTF-8 payload was accepted")

def test_json_dates_normalizes_datetime_and_date_objects():
    from datetime import date, datetime, timezone

    record = {
        "started_at": datetime(2026, 1, 2, tzinfo=timezone.utc),
        "run_date": date(2026, 1, 2),
        "name": "ok",
    }
    out = DatabaseRepository._json_dates(record)
    assert out["started_at"] == "2026-01-02T00:00:00+00:00"
    assert out["run_date"] == "2026-01-02"
    assert out["name"] == "ok"

def test_saved_payload_validation_rejects_invalid_schema_version():
    from fastapi import HTTPException
    from api.main import _validate_saved_payload

    try:
        _validate_saved_payload("profile", {"schema_version": "1"})
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("invalid schema_version accepted")

def test_saved_payload_validation_stamps_schema_version_and_checks_types():
    from fastapi import HTTPException
    from api.main import _validate_saved_payload

    out = _validate_saved_payload("search", {"city": "Bengaluru"})
    assert out["schema_version"] == 1
    try:
        _validate_saved_payload("profile", {"profile": []})
    except HTTPException as exc:
        assert exc.status_code == 422
    else:
        raise AssertionError("invalid profile type accepted")
