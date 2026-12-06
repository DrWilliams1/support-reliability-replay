"""Recompute data-quality facts directly from the pinned, unmodified UCI ZIP."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "uci_incidents.zip"
DATE_FIELDS = ("opened_at", "sys_created_at", "sys_updated_at", "resolved_at", "closed_at")
KNOWN_STATES = {
    "New", "Active", "Awaiting User Info", "Awaiting Vendor", "Awaiting Problem",
    "Awaiting Evidence", "Resolved", "Closed",
}


@lru_cache(maxsize=None)
def parse_date(value: str) -> datetime | None:
    if value in ("", "?"):
        return None
    return datetime.strptime(value, "%d/%m/%Y %H:%M")


def audit_source(path: Path = SOURCE) -> dict:
    archive = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        payload = z.read("incident_event_log.csv")
    rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8"))))
    dates = {field: [parse_date(r[field]) for r in rows] for field in DATE_FIELDS}
    groups: dict[tuple[str, datetime], list[dict]] = defaultdict(list)
    incidents: dict[str, list[dict]] = defaultdict(list)
    for row, updated_at in zip(rows, dates["sys_updated_at"]):
        groups[(row["number"], updated_at)].append(row)
        incidents[row["number"]].append(row)
    ties = [values for values in groups.values() if len(values) > 1]
    max_mod_conflicts = 0
    for values in ties:
        latest_mod = max(int(row["sys_mod_count"]) for row in values)
        latest = [row for row in values if int(row["sys_mod_count"]) == latest_mod]
        max_mod_conflicts += len({tuple(row.values()) for row in latest}) > 1
    counter_decreases = Counter()
    latest_states = Counter()
    latest_open_before_update = 0
    for values in incidents.values():
        ordered = sorted(values, key=lambda row: (parse_date(row["sys_updated_at"]), int(row["sys_mod_count"])))
        latest_states[ordered[-1]["incident_state"]] += 1
        latest_open_before_update += parse_date(ordered[-1]["opened_at"]) > parse_date(ordered[-1]["sys_updated_at"])
        for field in ("sys_mod_count", "reassignment_count", "reopen_count"):
            counter_decreases[field] += sum(int(b[field]) < int(a[field]) for a, b in zip(ordered, ordered[1:]))
    return {
        "archive_sha256": hashlib.sha256(archive).hexdigest(),
        "archive_bytes": len(archive),
        "csv_sha256": hashlib.sha256(payload).hexdigest(),
        "csv_bytes": len(payload),
        "rows": len(rows),
        "incidents": len(incidents),
        "columns": list(rows[0]),
        "timestamp_format": "day/month/year hour:minute; timezone not specified by source",
        "date_fields": {
            field: {
                "present_rows": sum(value is not None for value in values),
                "missing_rows": sum(value is None for value in values),
                "min": min(value for value in values if value is not None).isoformat(timespec="minutes"),
                "max": max(value for value in values if value is not None).isoformat(timespec="minutes"),
            }
            for field, values in dates.items()
        },
        "future_relative_to_row_update": {
            field: sum(value is not None and updated_at is not None and value > updated_at
                       for value, updated_at in zip(dates[field], dates["sys_updated_at"]))
            for field in ("opened_at", "sys_created_at", "resolved_at", "closed_at")
        },
        "state_rows": dict(sorted(Counter(row["incident_state"] for row in rows).items())),
        "unknown_state_rows": sum(row["incident_state"] not in KNOWN_STATES for row in rows),
        "state_active_rows": [
            {"state": state, "active": active, "rows": count}
            for (state, active), count in sorted(Counter((r["incident_state"], r["active"]) for r in rows).items())
        ],
        "same_incident_update_time_groups": len(ties),
        "rows_in_time_tie_groups": sum(map(len, ties)),
        "time_tie_groups_with_multiple_mod_counts": sum(len({r["sys_mod_count"] for r in values}) > 1 for values in ties),
        "time_tie_groups_with_conflicting_max_mod_rows": max_mod_conflicts,
        "exact_duplicate_full_rows": len(rows) - len({tuple(row.values()) for row in rows}),
        "counter_decreases_between_time_ordered_rows": dict(sorted(counter_decreases.items())),
        "latest_state_incidents": dict(sorted(latest_states.items())),
        "latest_opened_after_update_incidents": latest_open_before_update,
        "missing_values_per_column": {
            field: sum(row[field] in ("", "?") for row in rows) for field in rows[0]
        },
        "interpretation": [
            "Counts are source-row facts, not estimates of the organization's total support workload.",
            "Rows contain enriched eventual outcome fields; those fields are not reliable evidence of knowledge available at row-update time.",
            "Timestamp ties are ordered by sys_mod_count; any unresolved conflicting tie must remain flagged rather than silently ordered by file position.",
            "Counters are cumulative values on each row and must not be summed across incident histories.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "source_audit.json")
    args = parser.parse_args()
    result = audit_source(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Audited {result['rows']:,} rows and {result['incidents']:,} incidents: {args.output}")


if __name__ == "__main__":
    main()
