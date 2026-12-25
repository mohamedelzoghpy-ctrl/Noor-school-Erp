#!/usr/bin/env python3
"""Small stdlib-only API benchmark for a seeded performance school.

Examples (inside the api container, where the API listens on port 8000):

    python scripts/seed_perf.py --students 50000 --invoices 5000
    python scripts/bench_api.py --school-code PERF --rounds 5

From the host, point it to the published API port:

    python backend/scripts/bench_api.py --base-url http://127.0.0.1:8001 --school-code PERF
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any, Dict, List, Optional


class ApiClient:
    def __init__(self, base_url: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.token: Optional[str] = None

    def request(
        self,
        method: str,
        path: str,
        body: Optional[dict] = None,
        auth: bool = True,
    ) -> tuple[int, bytes, float]:
        url = f"{self.base_url}/api/v1{path}"
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                return response.status, response.read(), (time.perf_counter() - started) * 1000
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), (time.perf_counter() - started) * 1000

    def login(self, username: str, password: str, school_code: str) -> None:
        status, raw, _ = self.request(
            "POST",
            "/auth/login",
            {"username": username, "password": password, "school_code": school_code},
            auth=False,
        )
        if status != 200:
            raise SystemExit(f"login failed ({status}): {raw[:300].decode('utf-8', 'replace')}")
        payload = json.loads(raw)
        self.token = payload["access_token"]

    def get_json(self, path: str) -> Any:
        status, raw, _ = self.request("GET", path)
        if status != 200:
            return None
        return json.loads(raw)


def percentile(samples: List[float], fraction: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
    return ordered[index]


def bench(client: ApiClient, path: str, rounds: int, warmup: int) -> Dict[str, Any]:
    for _ in range(warmup):
        status, raw, _ = client.request("GET", path)
        if status >= 400 and status != 401:
            break
    samples: List[float] = []
    last_status = 0
    last_size = 0
    last_error = ""
    for _ in range(rounds):
        status, raw, elapsed = client.request("GET", path)
        samples.append(elapsed)
        last_status = status
        last_size = len(raw)
        if status >= 400:
            last_error = raw[:160].decode("utf-8", "replace")
    return {
        "path": path,
        "status": last_status,
        "size": last_size,
        "mean": statistics.fmean(samples) if samples else 0.0,
        "p50": percentile(samples, 0.50),
        "p95": percentile(samples, 0.95),
        "error": last_error,
    }


def build_endpoints(client: ApiClient) -> List[str]:
    endpoints = [
        "/auth/me",
        "/students?page=1&page_size=20",
        "/students?search=" + urllib.parse.quote("طالب أداء 4") + "&page=1&page_size=20",
        "/journal-entries?page=1&page_size=20",
        "/hr/payroll-runs?page=1&page_size=20",
        "/transport/assignments?page=1&page_size=20",
        "/inventory/items?page=1&page_size=20",
        "/inventory/movements?page=1&page_size=20",
        "/reports/dashboard",
        "/notifications?limit=100",
    ]
    years = client.get_json("/academic-years")
    year = None
    if isinstance(years, list) and years:
        year = next((item for item in years if item.get("is_active")), years[0])
    if year:
        year_id = year["id"]
        endpoints.insert(2, f"/invoices?academic_year_id={year_id}&page=1&page_size=20")
        endpoints.append(f"/reports/fees?academic_year_id={year_id}")
        endpoints.append(f"/reports/fees/export?academic_year_id={year_id}")
        terms = client.get_json(f"/academic-years/{year_id}/terms")
        if isinstance(terms, list) and terms:
            term_id = terms[0]["id"]
            endpoints.append(
                f"/terms/{term_id}/results?academic_year_id={year_id}&page=1&page_size=50"
            )
    today = date.today()
    endpoints.append(
        f"/reports/attendance?from_date={today - timedelta(days=7)}&to_date={today}"
    )
    return endpoints


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--school-code", default="PERF")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="Admin@12345")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--warmup", type=int, default=1)
    args = parser.parse_args()

    client = ApiClient(args.base_url)
    client.login(args.username, args.password, args.school_code)
    endpoints = build_endpoints(client)
    print(f"Benchmarking {len(endpoints)} endpoints x {args.rounds} rounds against {args.base_url}\n")
    header = f"{'endpoint':<72} {'status':>6} {'p50 ms':>9} {'p95 ms':>9} {'mean ms':>9} {'bytes':>9}"
    print(header)
    print("-" * len(header))
    for path in endpoints:
        result = bench(client, path, args.rounds, args.warmup)
        print(
            f"{path[:72]:<72} {result['status']:>6} {result['p50']:>9.1f} "
            f"{result['p95']:>9.1f} {result['mean']:>9.1f} {result['size']:>9}",
            flush=True,
        )
        if result["error"]:
            print(f"    error: {result['error']}", flush=True)


if __name__ == "__main__":
    main()
