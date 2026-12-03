import os

import pytest

psycopg = pytest.importorskip("psycopg")


@pytest.mark.skipif(not (os.getenv("DATABASE_URL") or "").startswith("postgres"), reason="DATABASE_URL not set to postgres")
def test_postgres_repository_roundtrip(tmp_path):
    import uuid
    from database.repository import DatabaseRepository

    user_id = f"test-{uuid.uuid4()}"
    repo = DatabaseRepository(os.getenv("DATABASE_URL"))
    repo.save_user_data(user_id, "profile", {"role": "Engineer", "schema_version": 1})
    rows = repo.list_user_data(user_id, "profile")
    assert rows and rows[0]["payload"]["role"] == "Engineer"
    assert rows[0]["user_id"] == user_id
