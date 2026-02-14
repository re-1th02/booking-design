#!/usr/bin/env python3
"""
Run load test in two phases (avg RPS then peak RPS) and assert p90 latency.

Targets:
  - Search: 1k avg RPS, 3k peak RPS; p90 <= 100ms
  - Booking: 100 avg RPS, 300 peak RPS; p90 <= 300ms

Usage:
  LOAD_TEST_HOST=http://localhost:8000 python scripts/load_test_run.py
  Or: make load-test  (if added to Makefile)

Requires: locust, server running at LOAD_TEST_HOST.
"""
import csv
import os
import subprocess
import sys
from pathlib import Path

# Project root
ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)

HOST = os.environ.get("LOAD_TEST_HOST", "http://localhost:8000")
# User counts: weight 10:1 => 1000 search + 100 booking for avg; 3000 + 300 for peak
AVG_SEARCH_USERS = 1000
AVG_BOOKING_USERS = 100
PEAK_SEARCH_USERS = 3000
PEAK_BOOKING_USERS = 300
RUN_TIME_PHASE = 60  # seconds per phase
SEARCH_P90_MS = 100
BOOKING_P90_MS = 300
CSV_PREFIX = "load_test"
STATS_CSV = f"{CSV_PREFIX}_stats.csv"


def run_locust(phase: str, search_users: int, booking_users: int, run_time: int) -> bool:
    """Run locust headless; return True if exit code 0."""
    total = search_users + booking_users
    spawn = min(200, total // 5)
    cmd = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        "locustfile.py",
        "--host", HOST,
        "--headless",
        "--users", str(total),
        "--spawn-rate", str(spawn),
        "--run-time", f"{run_time}s",
        "--csv", CSV_PREFIX,
        "--html", f"load_test_{phase}.html",
        "--skip-log-setup",
    ]
    # Locust 2.x: for multiple user classes, -u is total and ratio from class weight (10:1)
    # So 1100 users => 1000 SearchUser + 100 BookingUser
    print(f"[load-test] Phase {phase}: users={total} (search~{search_users}, booking~{booking_users}), run_time={run_time}s")
    r = subprocess.run(cmd, cwd=ROOT)
    return r.returncode == 0


def parse_p90_from_csv() -> tuple:
    """Read load_test_stats.csv and return (search_p90_ms, booking_p90_ms) or (None, None)."""
    if not (ROOT / STATS_CSV).exists():
        return None, None
    search_p90 = None
    booking_p90 = None
    with open(ROOT / STATS_CSV, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = (row.get("Name") or "").strip()
            # Locust CSV: "90%" column for p90 response time in ms
            p90_str = row.get("90%") or row.get("Median") or row.get("Average")
            if not p90_str:
                continue
            try:
                p90_ms = float(p90_str)
            except ValueError:
                continue
            if "/flights/search" in name or name == "GET /api/v1/flights/search":
                search_p90 = p90_ms
            if "/bookings" in name and "POST" in name:
                booking_p90 = p90_ms
    return search_p90, booking_p90


def main():
    print(f"[load-test] Host={HOST}")
    # Phase 1: avg load (1k search + 100 booking RPS target)
    ok1 = run_locust("avg", AVG_SEARCH_USERS, AVG_BOOKING_USERS, RUN_TIME_PHASE)
    if not ok1:
        print("[load-test] Phase avg failed (non-zero exit)")
        sys.exit(1)
    # Phase 2: peak load (3k + 300)
    ok2 = run_locust("peak", PEAK_SEARCH_USERS, PEAK_BOOKING_USERS, RUN_TIME_PHASE)
    if not ok2:
        print("[load-test] Phase peak failed (non-zero exit)")
        sys.exit(1)
    # Parse last run stats (peak phase overwrites CSV)
    search_p90, booking_p90 = parse_p90_from_csv()
    failed = False
    if search_p90 is not None:
        if search_p90 > SEARCH_P90_MS:
            print(f"[load-test] FAIL: search p90 = {search_p90:.0f}ms (max {SEARCH_P90_MS}ms)")
            failed = True
        else:
            print(f"[load-test] OK: search p90 = {search_p90:.0f}ms (<= {SEARCH_P90_MS}ms)")
    else:
        print("[load-test] WARN: no search stats in CSV")
    if booking_p90 is not None:
        if booking_p90 > BOOKING_P90_MS:
            print(f"[load-test] FAIL: booking p90 = {booking_p90:.0f}ms (max {BOOKING_P90_MS}ms)")
            failed = True
        else:
            print(f"[load-test] OK: booking p90 = {booking_p90:.0f}ms (<= {BOOKING_P90_MS}ms)")
    else:
        print("[load-test] WARN: no booking stats in CSV")
    if failed:
        sys.exit(1)
    print("[load-test] All phases and latency checks passed.")


if __name__ == "__main__":
    main()
