"""Run behavioral tests and independently reconcile the published real-data results."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
EXPECTED_SHA256 = "6294e29a311647306bfdfc85783f7df66517c197b9cd49aa5ee36ba9c525d1d6"


def verify() -> dict:
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="test*.py")
    outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    if not outcome.wasSuccessful() or outcome.testsRun == 0:
        raise AssertionError("Behavioral tests failed or no tests were discovered")
    source = ROOT / "data" / "uci_incidents.zip"
    if hashlib.sha256(source.read_bytes()).hexdigest() != EXPECTED_SHA256:
        raise AssertionError("Bundled source does not match the pinned UCI archive")
    from analyze import DEFAULT_CUTOFF, run_analysis
    from app import create_app
    from replay import filter_rows, load_events, snapshot
    measured = run_analysis(source)
    baseline = json.loads((ROOT / "results" / "replay_summary.json").read_text(encoding="utf-8"))
    if measured != baseline:
        raise AssertionError("Recomputed analysis differs from the saved result baseline")
    app = create_app(data_path=source)
    app.config.update(TESTING=True)
    client = app.test_client()
    # A complete real-data export must match the queue predicate, even though
    # only one page is rendered. Comparison uses incident IDs and source rows.
    params = {"cutoff": DEFAULT_CUTOFF, "min_age": "48", "threshold": "48"}
    response = client.get("/export.csv", query_string=params)
    if response.status_code != 200:
        raise AssertionError("Real-data queue export failed")
    exported = list(csv.DictReader(io.StringIO(response.get_data(as_text=True).lstrip("\ufeff"))))
    expected = filter_rows(snapshot(load_events(source), DEFAULT_CUTOFF), min_age=48)
    if {row["number"] for row in exported} != {row["number"] for row in expected} or len(exported) != len(expected):
        raise AssertionError("Real-data export does not match the entire filtered cohort")
    report = {
        "passed": True,
        "behavioral_tests": outcome.testsRun,
        "source_sha256_verified": True,
        "saved_analysis_reproduced": True,
        "analysis_reconciliation_checks": measured["reconciliation"]["check_count"],
        "real_data_export_rows_verified": len(exported),
        "verification_scope": "Python behavioral tests, in-process Flask HTTP tests, source checksum, raw-CSV reconciliation, saved-result reproduction, and complete filtered export. No interactive browser rendering test is claimed.",
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional JSON verification report")
    args = parser.parse_args()
    try:
        report = verify()
    except (AssertionError, OSError, ValueError) as error:
        print(f"Verification failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
