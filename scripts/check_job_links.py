#!/usr/bin/env python3
"""Lightweight link health check for job source URLs.

Usage:
  python scripts/check_job_links.py --input data/processed/jobs.json --limit 100 --timeout 8
Outputs JSON report to stdout. Marks status: ok, redirect, broken, timeout, error.
"""
from __future__ import annotations
import argparse, json, sys, time, urllib.request, urllib.error
from pathlib import Path


def check_url(url: str, timeout: int = 8) -> dict:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "BizChat-LinkCheck/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = getattr(resp, "status", 200)
            return {"url": url, "status": "ok" if code < 400 else "broken", "http_status": code}
    except urllib.error.HTTPError as e:
        if e.code in (405, 403):
            # some sites block HEAD
            try:
                req2 = urllib.request.Request(url, headers={"User-Agent": "BizChat-LinkCheck/1.0"})
                with urllib.request.urlopen(req2, timeout=timeout) as resp:
                    code = getattr(resp, "status", 200)
                    return {"url": url, "status": "ok" if code < 400 else "broken", "http_status": code}
            except Exception as e2:
                return {"url": url, "status": "error", "error": str(e2)[:200]}
        return {"url": url, "status": "broken", "http_status": e.code}
    except Exception as e:
        msg = str(e).lower()
        status = "timeout" if "timed out" in msg or "timeout" in msg else "error"
        return {"url": url, "status": status, "error": str(e)[:200]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--timeout", type=int, default=8)
    args = ap.parse_args()
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    jobs = data if isinstance(data, list) else data.get("jobs") or data.get("items") or []
    seen = set()
    results = []
    for job in jobs:
        url = str(job.get("source_url") or job.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        results.append(check_url(url, timeout=args.timeout))
        if len(results) >= args.limit:
            break
        time.sleep(0.2)
    summary = {}
    for r in results:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    json.dump({"checked": len(results), "summary": summary, "results": results}, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
