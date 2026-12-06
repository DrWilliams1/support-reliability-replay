"""Reproduce the historical replay experiment from the bundled real source."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import zipfile

from replay import DATA_PATH, compare, filter_rows, incident_history, load_events, snapshot, source_bounds, summarize

ROOT = Path(__file__).resolve().parent
DEFAULT_CUTOFF = "2016-04-01T18:00"
CUTOFFS = ("2016-03-15T18:00", DEFAULT_CUTOFF, "2016-05-01T18:00", "2017-02-18T15:00")
START = "2016-03-31T18:00"
THRESHOLDS = (4, 24, 48, 72, 168)
BUCKETS = ("unresolved", "resolved", "closed", "unknown", "ambiguous")


@lru_cache(maxsize=None)
def raw_time(value: str) -> datetime | None:
    return None if value in ("?", "") else datetime.strptime(value, "%d/%m/%Y %H:%M")


def raw_oracle(path: Path, cutoffs: tuple[str, ...]) -> dict[str, dict]:
    """Independent raw-CSV selection, without replay's loader or date parser.

    The pinned real source has no conflicting equal-time/equal-counter winners;
    synthetic tests exercise that ambiguity policy separately.
    """
    limits = {text: datetime.fromisoformat(text) for text in cutoffs}
    selected: dict[str, dict] = {text: {} for text in cutoffs}
    with zipfile.ZipFile(path) as archive:
        with archive.open("incident_event_log.csv") as file:
            for source_row, row in enumerate(csv.DictReader(io.TextIOWrapper(file, encoding="utf-8")), 1):
                stamp = raw_time(row["sys_updated_at"])
                if stamp is None:
                    continue
                key = (stamp, int(row["sys_mod_count"]))
                for text, cutoff in limits.items():
                    if stamp > cutoff:
                        continue
                    previous = selected[text].get(row["number"])
                    if previous is None or key > previous["key"]:
                        selected[text][row["number"]] = {"key": key, "source_rows": [source_row], "raw": row}
                    elif key == previous["key"]:
                        previous["source_rows"].append(source_row)
    return selected


def run_analysis(path: Path = DATA_PATH) -> dict:
    events = load_events(path)
    bounds = source_bounds(events)
    observed = {cutoff: snapshot(events, cutoff) for cutoff in CUTOFFS}
    oracle = raw_oracle(path, CUTOFFS)
    checks = []

    def check(name: str, passed: bool, evidence: str) -> None:
        checks.append({"name": name, "passed": bool(passed), "evidence": evidence})
        if not passed:
            raise AssertionError(f"Reconciliation failed: {name}: {evidence}")

    cutoff_summary = []
    for cutoff, rows in observed.items():
        summary = summarize(rows, threshold_hours=48)
        cutoff_summary.append({"cutoff": cutoff, **summary})
        ids = {row["number"] for row in rows}
        selected_ids = set(oracle[cutoff])
        check(f"{cutoff}: unique incident rows", len(rows) == len(ids), f"{len(rows)} rows; {len(ids)} unique IDs")
        check(f"{cutoff}: raw source cohort", ids == selected_ids, f"{len(selected_ids)} IDs found independently in raw CSV")
        check(f"{cutoff}: raw source winners", all(sorted(row["source_rows"]) == sorted(oracle[cutoff][row["number"]]["source_rows"]) for row in rows), "Latest eligible timestamp and update counter independently selected from raw CSV")
        check(f"{cutoff}: cutoff isolation", all(row["sys_updated_at"] <= cutoff for row in rows), "Every selected observation is at or before the cutoff")
        check(f"{cutoff}: partition reconciliation", sum(summary[key] for key in BUCKETS) == summary["observed"] == len(rows), f"Bucket counts sum to {len(rows)}")
        check(f"{cutoff}: completed rows excluded from aging", all(row["age_hours"] is None for row in rows if row["bucket"] != "unresolved"), "Only unresolved incidents contribute elapsed age")
        check(f"{cutoff}: nonnegative valid ages", all(row["age_hours"] is None or row["age_hours"] >= 0 for row in rows), "Invalid ages do not become negative durations")

    rows = observed[DEFAULT_CUTOFF]
    sensitivity = [{"threshold_hours": value, "aged_unresolved": summarize(rows, value)["aged_unresolved"]} for value in THRESHOLDS]
    check("threshold sensitivity is monotonic", all(a["aged_unresolved"] >= b["aged_unresolved"] for a, b in zip(sensitivity, sensitivity[1:])), "Raising the review threshold cannot increase the flagged count")
    priority_summary = []
    for priority in sorted({row["priority"] for row in rows}):
        priority_summary.append({"priority": priority, **summarize(filter_rows(rows, priority=priority))})
    check("priority cohorts partition observed rows", sum(row["observed"] for row in priority_summary) == len(rows), "Priority summaries contain the entire default cohort exactly once")
    for value in THRESHOLDS:
        expected = sum(row["bucket"] == "unresolved" and row["age_hours"] is not None and row["age_hours"] >= value for row in rows)
        check(f"{value}-hour boundary count", len(filter_rows(rows, min_age=value)) == expected, f"Direct predicate and filter agree for {expected} incidents")

    endpoint = compare(events, START, DEFAULT_CUTOFF)
    start_rows = snapshot(events, START)
    start_ids = {row["number"] for row in start_rows}
    end_ids = {row["number"] for row in rows}
    check("comparison partitions union", sum(endpoint["counts"].values()) == len(endpoint["rows"]) == len(start_ids | end_ids), f"{len(start_ids | end_ids)} incidents in endpoint union")
    check("comparison newly observed IDs", {row["number"] for row in endpoint["rows"] if row["change"] == "newly_observed"} == end_ids - start_ids, "Newly observed is an endpoint set difference, not all incident openings")

    # This intentionally invalid alternative demonstrates why a current-state
    # snapshot cannot be substituted for a historical queue.
    final = {row["number"]: row for row in observed[CUTOFFS[-1]]}
    naive = [final[row["number"]] for row in rows]
    leakage = {
        "cutoff": DEFAULT_CUTOFF,
        "eligible_incidents": len(rows),
        "naive_final_rows_after_cutoff": sum(row["sys_updated_at"] > DEFAULT_CUTOFF for row in naive),
        "reported_state_changed_by_final_row": sum(row["incident_state"] != final[row["number"]]["incident_state"] for row in rows),
        "assignment_group_changed_by_final_row": sum(row["assignment_group"] != final[row["number"]]["assignment_group"] for row in rows),
        "priority_changed_by_final_row": sum(row["priority"] != final[row["number"]]["priority"] for row in rows),
        "correct_unresolved": summarize(rows)["unresolved"],
        "naive_final_unresolved": summarize(naive)["unresolved"],
        "interpretation": "The naive alternative uses eventual rows for the same observed incident cohort; it is deliberately invalid for historical decision support. Differences are not predictive-model accuracy scores.",
    }
    early_cutoff = "2016-02-29T06:00"
    example_rows = [row for row in snapshot(events, early_cutoff) if row["number"] == "INC0000045"]
    example = example_rows[0]
    check("early example remains unresolved", example["bucket"] == "unresolved", "INC0000045 has enriched future outcomes, which cannot establish completion at 06:00")
    check("early example excludes future observations", all(row["sys_updated_at"] <= early_cutoff for row in incident_history(events, "INC0000045", early_cutoff)), "Timeline and queue honor the same cutoff")
    return {
        "source": {"archive_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **bounds},
        "cutoff_summary": cutoff_summary,
        "priority_summary": priority_summary,
        "threshold_sensitivity": sensitivity,
        "comparison": {"start": START, "end": DEFAULT_CUTOFF, "counts": endpoint["counts"]},
        "future_leakage_experiment": leakage,
        "early_incident_example": {"cutoff": early_cutoff, "number": example["number"], "selected_source_rows": example["source_rows"], "reported_state": example["incident_state"], "bucket": example["bucket"], "age_hours": example["age_hours"], "flags": example["flags"]},
        "reconciliation": {"passed": all(check["passed"] for check in checks), "check_count": len(checks), "checks": checks},
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(result: dict, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "replay_summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for field in ("cutoff_summary", "priority_summary", "threshold_sensitivity"):
        write_csv(output_dir / f"{field}.csv", result[field])
    write_csv(output_dir / "comparison_summary.csv", [{"start": result["comparison"]["start"], "end": result["comparison"]["end"], "change": key, "incidents": count} for key, count in sorted(result["comparison"]["counts"].items())])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DATA_PATH)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    result = run_analysis(args.source)
    write_outputs(result, args.output_dir)
    print(f"Reproduced {len(result['cutoff_summary'])} historical snapshots; {result['reconciliation']['check_count']} reconciliation checks passed.")
    print(f"Saved results to {args.output_dir}")


if __name__ == "__main__":
    main()
