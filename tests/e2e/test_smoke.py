"""Browser smoke tests (Playwright).

Run locally after installing dev deps:
  pip install pytest-playwright
  playwright install chromium
  pytest tests/e2e -q
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def mock_api_server():
    port = _free_port()
    jobs = {
        "items": [
            {
                "job_id": "mock-1",
                "title": "Software Engineer",
                "company": "MockCo",
                "location": "Bengaluru",
                "cities": ["Bengaluru"],
                "salary_min_lpa": 10,
                "salary_max_lpa": 20,
                "salary_mid_lpa": 15,
                "experience_min": 2,
                "remote_type": "Hybrid",
                "source": "mock",
                "source_url": "https://example.com/job/1",
                "posted_date": "2026-12-01",
                "description": "Python role",
                "skills": ["Python", "SQL"],
                "freshness_status": "current",
                "age_days": 2,
                "last_verified": "2026-12-02",
                "collected_at": "2026-12-02",
                "source_type": "test",
                "employment_type": "fulltime",
                "listing_status": "unknown",
                "verification_status": "observed",
                "last_verified_at": "",
            }
        ],
        "total": 1,
        "page": 1,
        "page_size": 100,
    }
    quality = {
        "metadata": {"latest_collected_at": "2026-12-02", "freshness_cutoff_days": 30},
        "freshness_cutoff_days": 30,
        "freshness_cutoff_date": "2026-11-02",
        "freshness_counts": {"current": 1, "stale": 0, "unknown": 0},
        "dataset_scope": {"row_count": 1, "source_count": 1, "company_count": 1, "sources": ["mock"], "locations": ["Bengaluru"], "location_count": 1},
    }

    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, status, body):
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path.startswith("/api/jobs"):
                self._send(200, jobs)
            elif self.path.startswith("/api/data-quality"):
                self._send(200, quality)
            elif self.path.startswith("/api/overview"):
                self._send(200, {"jobs_tracked":1,"median_salary_lpa":15,"top_skill":"Python","top_skill_jobs":1,"leading_city":"Bengaluru","leading_city_jobs":1,"cities":1,"companies":1,"sources":1,"posted_from":"2026-12-01","posted_to":"2026-12-01"})
            elif self.path.startswith("/api/skills") or self.path.startswith("/api/skill-demand"):
                self._send(200, [{"skill":"Python","jobs":1,"share":1.0}])
            elif self.path.startswith("/api/locations"):
                self._send(200, [{"location":"Bengaluru","jobs":1,"median_salary_lpa":15}])
            elif self.path.startswith("/api/salaries"):
                self._send(200, {"by_location":[],"by_skill":[]})
            elif self.path.startswith("/api/analytics/"):
                self._send(200, {"items":[],"metadata":quality["metadata"]})
            elif self.path.startswith("/api/recommendations") or self.path.startswith("/api/learning-recommendations"):
                self._send(200, [])
            else:
                self._send(200, {})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode() or "{}")
            except Exception:
                body = {}
            if self.path.startswith("/api/resume/parse"):
                self._send(200, {"profile":{"skills":["Python","SQL"],"titles":["Software Engineer"],"years_experience":3,"education":[],"projects":[],"redacted_text":"[REDACTED]"},"warnings":[]})
            elif self.path.startswith("/api/resume/match"):
                self._send(200, {"items":[{"job_id":"mock-1","title":"Software Engineer","company":"MockCo","location":"Bengaluru","source":"mock","source_url":"https://example.com/job/1","remote_type":"Hybrid","skills":["Python","SQL"],"matched_skills":["Python","SQL"],"missing_skills":[],"score":88.0,"reason":"Good fit","breakdown":{},"freshness_status":"current","age_days":2,"last_verified":"2026-12-02","collected_at":"2026-12-02"}],"roles":[{"role":"Software Engineering","score":88.0,"jobs":1}],"gaps":[],"total":1,"integration":"deterministic"})
            elif self.path.startswith("/api/saved/"):
                self._send(200, {"id":"1","user_id":"u1","data_type":"profile","payload":body,"created_at":"2026-12-01T00:00:00Z","updated_at":"2026-12-01T00:00:00Z"})
            elif self.path.startswith("/api/chat"):
                self._send(200, {"supported":True,"intent":"top_skills","result":[],"message":"ok"})
            else:
                self._send(200, {})

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            self.end_headers()

        def log_message(self, fmt, *args):
            return

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


@pytest.fixture(scope="session")
def frontend_server(mock_api_server):
    port = _free_port()
    # Serve a temp copy with API URL pointing to mock
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        for item in FRONTEND.iterdir():
            if item.is_file():
                (tmpdir / item.name).write_bytes(item.read_bytes())
        cfg = tmpdir / "config.js"
        cfg.write_text(
            f"window.BIZCHAT_CONFIG = window.BIZCHAT_CONFIG || {{ apiUrl: '{mock_api_server}/api' }};",
            encoding="utf-8",
        )
        proc = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(port), "--directory", str(tmpdir)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            proc.terminate()
            raise RuntimeError("frontend server did not start")
        yield f"http://127.0.0.1:{port}"
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture
def page(frontend_server, playwright):
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    page.goto(frontend_server, wait_until="networkidle", timeout=15000)
    yield page
    context.close()
    browser.close()


def test_scope_routing_tabs(page):
    expect(page.locator("#page-title")).to_contain_text("Bengaluru")
    page.locator("#scope-india").click()
    expect(page.locator("#page-title")).to_contain_text("India Insights")
    page.locator("#scope-bengaluru").click()
    expect(page.locator("#page-title")).to_contain_text("Bengaluru")


def test_stale_toggle_exists_on_bengaluru_jobs(page):
    page.locator("#scope-bengaluru").click()
    expect(page.locator("text=Include older or unknown-date listings")).to_be_visible()


def test_auth_modal_opens(page):
    page.locator("#avatar").click()
    expect(page.locator("#account-modal")).to_be_visible()
    expect(page.locator("#account-title")).to_contain_text("Your account")

def test_resume_parse_and_match_flow(page):
    page.get_by_role("button", name="Upload Resume").click()
    page.locator("#jm-text").fill("Software Engineer\nPython SQL\n3 years experience")
    page.get_by_role("button", name="Parse pasted text").click()
    expect(page.locator("text=Resume parsed")).to_be_visible(timeout=10000)
    page.get_by_role("button", name="Continue to My Matches").click()
    page.get_by_role("button", name="Find my matches").click()
    expect(page.locator("text=Matching complete")).to_be_visible(timeout=10000)
    expect(page.locator("text=MockCo")).to_be_visible()
