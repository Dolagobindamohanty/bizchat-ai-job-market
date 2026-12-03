from fastapi.testclient import TestClient
import api.main as main
from api.auth import admin_user, current_user


def _client(user="user-1", admin=False):
    main.RequestGuardMiddleware._requests.clear()
    app = main.app
    app.dependency_overrides[current_user] = lambda: user
    if admin:
        app.dependency_overrides[admin_user] = lambda: user
    else:
        app.dependency_overrides.pop(admin_user, None)
    return TestClient(app)


def teardown_function():
    main.app.dependency_overrides.pop(current_user, None)
    main.app.dependency_overrides.pop(admin_user, None)


def test_saved_jobs_patch_and_legacy_migration(monkeypatch):
    client = _client()
    # seed legacy blob
    repo = main.get_repository()
    repo.save_user_data("user-1", "saved_jobs", {"schema_version": 1, "jobs": [{"job_id": "j1", "title": "A", "status": "saved"}]})
    got = client.get("/api/saved/jobs")
    assert got.status_code == 200
    jobs = got.json()[0]["payload"]["jobs"]
    assert any(j["job_id"] == "j1" for j in jobs)
    # patch
    patched = client.patch("/api/saved/jobs/j1", json={"status": "applied", "deadline": "2026-12-31"})
    assert patched.status_code == 200
    jobs = patched.json()["payload"]["jobs"]
    j1 = [j for j in jobs if j["job_id"] == "j1"][0]
    assert j1["status"] == "applied"
    assert j1["deadline"] == "2026-12-31"
    # delete
    deleted = client.delete("/api/saved/jobs/j1")
    assert deleted.status_code == 200


def test_funnel_report_and_admin_job_reports(monkeypatch):
    client = _client(admin=True)
    r = client.post("/api/metrics/event", json={"event": "test_event"})
    assert r.status_code == 200
    report = client.get("/api/metrics/report?days=30")
    assert report.status_code == 200
    body = report.json()
    assert "counts" in body and "timeline" in body
    assert body["counts"].get("test_event", 0) >= 1
    jr = client.post("/api/jobs/report", json={"job_id": "job-x", "reason": "closed"})
    assert jr.status_code == 200
    admin = client.get("/api/admin/job-reports?limit=10")
    assert admin.status_code == 200
    assert "items" in admin.json()
