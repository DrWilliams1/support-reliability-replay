"""Reconstruct reported incident snapshots without looking beyond a cutoff.

Only observed state fields establish queue membership. The source log's enriched
resolution and closure dates are retained for audit, never used as event dates.
All durations are elapsed calendar hours in the source's undocumented timezone.
"""

from __future__ import annotations

import csv
from datetime import datetime
from functools import lru_cache
import io
import math
from pathlib import Path
import re
from statistics import median
from typing import Iterable
import zipfile


DATA_PATH = Path(__file__).resolve().parent / "data" / "uci_incidents.zip"
UNRESOLVED_STATES = frozenset({
    "New", "Active", "Awaiting User Info", "Awaiting Vendor",
    "Awaiting Problem", "Awaiting Evidence",
})
BUCKETS = ("unresolved", "resolved", "closed", "unknown", "ambiguous")
CHANGE_TYPES = (
    "newly_observed", "left_unresolved", "returned_to_unresolved",
    "still_unresolved", "other",
)
DATE_FIELDS = ("opened_at", "sys_updated_at", "resolved_at", "closed_at")
COUNTER_FIELDS = ("reassignment_count", "reopen_count", "sys_mod_count")
OPERATIONAL_FIELDS = (
    "incident_state", "active", "priority", "assignment_group", "category",
    "opened_at", "reassignment_count", "reopen_count",
)
_CUTOFF_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}\Z")


@lru_cache(maxsize=131_072)
def parse_cutoff(value: str) -> datetime:
    """Parse an exact ISO minute, without inventing a timezone for the data."""
    if not isinstance(value, str) or not _CUTOFF_PATTERN.fullmatch(value):
        raise ValueError("Use a timestamp in YYYY-MM-DDTHH:MM format without a timezone.")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError as exc:
        raise ValueError("The timestamp must be a valid calendar date and time.") from exc


@lru_cache(maxsize=131_072)
def _source_date(value: str) -> str | None:
    if value in ("", "?"):
        return None
    try:
        return datetime.strptime(value, "%d/%m/%Y %H:%M").isoformat(timespec="minutes")
    except (TypeError, ValueError):
        return None


def _optional_iso(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return parse_cutoff(value)
    except ValueError:
        return None


def _clean(value: object, fallback: str = "Unknown") -> str:
    if value is None or str(value).strip() in ("", "?"):
        return fallback
    return str(value).strip()


def _counter(value: object) -> int | None:
    # Booleans are deliberately not accepted as update counters.
    if isinstance(value, bool):
        return None
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def load_events(path: str | Path = DATA_PATH) -> list[dict]:
    """Read the fixed source archive; preserve CSV record numbers for traceability.

    ``source_row=1`` is the first data record after the CSV header. Missing values
    remain unknown. Invalid observation dates are preserved as None and cannot
    enter an as-of snapshot. The original source archive is never modified.
    """
    events: list[dict] = []
    required = {
        "number", "incident_state", "active", "priority", "assignment_group",
        "category", *DATE_FIELDS, *COUNTER_FIELDS,
    }
    with zipfile.ZipFile(Path(path)) as archive:
        if "incident_event_log.csv" not in archive.namelist():
            raise ValueError("The archive does not contain incident_event_log.csv.")
        with archive.open("incident_event_log.csv") as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError("Missing source columns: " + ", ".join(sorted(missing)))
            for record_number, source in enumerate(reader, start=1):
                number = _clean(source.get("number"), "")
                if not number:
                    raise ValueError(f"Source record {record_number} has no incident identifier.")
                flags: list[str] = []
                active_raw = _clean(source.get("active"), "").lower()
                active = {"true": True, "false": False}.get(active_raw)
                if active is None:
                    flags.append("unknown_active")
                row = {
                    "source_row": record_number,
                    "number": number,
                    "incident_state": _clean(source.get("incident_state")),
                    "active": active,
                    "priority": _clean(source.get("priority")),
                    "assignment_group": _clean(source.get("assignment_group")),
                    "category": _clean(source.get("category")),
                    "made_sla": _clean(source.get("made_sla")),
                }
                for name in DATE_FIELDS:
                    value = _clean(source.get(name), "")
                    row[name] = _source_date(value)
                    if value and row[name] is None:
                        flags.append("invalid_" + name)
                for name in COUNTER_FIELDS:
                    raw_value = _clean(source.get(name), "")
                    row[name] = _counter(raw_value)
                    if raw_value and row[name] is None:
                        flags.append("invalid_" + name)
                row["flags"] = flags
                events.append(row)
    return events


def source_bounds(events: list[dict]) -> dict:
    """Return observation coverage, not the operating lifetime of the service."""
    dates = [row.get("sys_updated_at") for row in events
             if _optional_iso(row.get("sys_updated_at")) is not None]
    return {
        "minimum": min(dates) if dates else None,
        "maximum": max(dates) if dates else None,
        "events": len(events),
        "incidents": len({row["number"] for row in events}),
    }


def _mod_order(row: dict) -> int:
    value = _counter(row.get("sys_mod_count"))
    return value if value is not None else -1


def _row_order(row: dict) -> tuple:
    return (row["sys_updated_at"], _mod_order(row), row["source_row"])


def _decorate(row: dict, cutoff: datetime) -> dict:
    """Add interpretable fields to a copy of one observation."""
    result = dict(row)
    flags = list(row.get("flags", []))
    observed = _optional_iso(row.get("sys_updated_at"))
    opened = _optional_iso(row.get("opened_at"))
    state = row.get("incident_state")
    active = row.get("active")
    if state in UNRESOLVED_STATES:
        bucket = "unresolved"
    elif state == "Resolved":
        bucket = "resolved"
    elif state == "Closed":
        bucket = "closed"
    else:
        bucket = "unknown"
        flags.append("unknown_state")

    if bucket != "unknown" and active is not None:
        expected_active = state != "Closed"
        if active is not expected_active:
            bucket = "unknown"
            flags.append("state_active_conflict")
    elif active is None:
        flags.append("unknown_active")

    for field, flag in (("resolved_at", "enriched_future_resolution"),
                        ("closed_at", "enriched_future_closure")):
        outcome = _optional_iso(row.get(field))
        if observed is not None and outcome is not None and outcome > observed:
            flags.append(flag)

    age = None
    if opened is None:
        flags.append("unknown_opened_at")
    elif opened > cutoff:
        flags.append("opened_after_cutoff")
    elif observed is not None and opened > observed:
        # Such a row cannot reliably establish when the incident was opened.
        flags.append("opened_after_observation")
    elif bucket == "unresolved":
        age = (cutoff - opened).total_seconds() / 3600

    result.update({
        "bucket": bucket,
        "age_hours": age,
        "stale_hours": ((cutoff - observed).total_seconds() / 3600
                        if observed is not None else None),
        "source_rows": [row["source_row"]],
        "duplicate_count": 0,
        "flags": sorted(set(flags)),
    })
    return result


def snapshot(events: Iterable[dict], cutoff: str) -> list[dict]:
    """Select the latest observable version of each incident at the cutoff.

    No later row supplies a missing earlier value. Within a minute, the source's
    cumulative update counter orders records. Conflicting tied maximum versions
    are explicitly ambiguous instead of silently selecting a measured state.
    """
    cutoff_date = parse_cutoff(cutoff)
    latest: dict[str, tuple[str, list[dict]]] = {}
    for row in events:
        observed = _optional_iso(row.get("sys_updated_at"))
        if observed is None or observed > cutoff_date:
            continue
        stamp = row["sys_updated_at"]
        current = latest.get(row["number"])
        if current is None or stamp > current[0]:
            latest[row["number"]] = (stamp, [row])
        elif stamp == current[0]:
            current[1].append(row)

    result: list[dict] = []
    for number in sorted(latest):
        candidates = latest[number][1]
        max_counter = max(_mod_order(row) for row in candidates)
        winners = sorted((row for row in candidates if _mod_order(row) == max_counter),
                         key=lambda row: row["source_row"])
        selected = _decorate(winners[0], cutoff_date)
        selected["source_rows"] = [row["source_row"] for row in winners]
        signatures = {tuple(row.get(key) for key in OPERATIONAL_FIELDS) for row in winners}
        flags = set(selected["flags"])
        # Retain flags from every tied winning record, including enriched outcomes.
        for row in winners[1:]:
            flags.update(_decorate(row, cutoff_date)["flags"])
        if len({_mod_order(row) for row in candidates}) > 1:
            flags.add("same_minute_updates")
        if len(signatures) > 1:
            selected["bucket"] = "ambiguous"
            selected["age_hours"] = None
            flags.add("conflicting_latest_versions")
        # Equality excludes source record position and derived parsing flags.
        raw_signatures = {
            tuple((key, repr(value)) for key, value in sorted(row.items())
                  if key not in ("source_row", "flags"))
            for row in winners
        }
        selected["duplicate_count"] = len(winners) - len(raw_signatures)
        if selected["duplicate_count"]:
            flags.add("duplicate_latest_records")
        selected["flags"] = sorted(flags)
        result.append(selected)
    return result


def _nonnegative(value: object, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite nonnegative number.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite nonnegative number.") from exc
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"{label} must be a finite nonnegative number.")
    return result


def filter_rows(rows: Iterable[dict], priority: str = "", group: str = "",
                state: str = "", min_age: float = 0.0) -> list[dict]:
    """Filter exact labels; state may be a bucket or a raw source-state label."""
    minimum_age = _nonnegative(min_age, "Minimum age")
    return [row for row in rows
            if (not priority or row.get("priority") == priority)
            and (not group or row.get("assignment_group") == group)
            and (not state or row.get("bucket" if state in BUCKETS else "incident_state") == state)
            and (minimum_age == 0 or
                 (row.get("age_hours") is not None and row["age_hours"] >= minimum_age))]


def summarize(rows: Iterable[dict], threshold_hours: float = 48.0) -> dict:
    """Summarize one selected snapshot; cumulative counters are never summed."""
    threshold = _nonnegative(threshold_hours, "Review threshold")
    selected = list(rows)
    open_rows = [row for row in selected if row["bucket"] == "unresolved"]
    ages = [row["age_hours"] for row in open_rows if row.get("age_hours") is not None]
    summary = {bucket: sum(row["bucket"] == bucket for row in selected) for bucket in BUCKETS}
    summary.update({
        "observed": len(selected),
        "aged_unresolved": sum(age >= threshold for age in ages),
        "age_known_unresolved": len(ages),
        "median_age_hours": median(ages) if ages else None,
        "reassigned_unresolved": sum((_counter(row.get("reassignment_count")) or 0) > 0
                                     for row in open_rows),
        "reopened_unresolved": sum((_counter(row.get("reopen_count")) or 0) > 0
                                   for row in open_rows),
        "flagged": sum(bool(row.get("flags")) for row in selected),
        "threshold_hours": threshold,
    })
    return summary


def incident_history(events: Iterable[dict], number: str, cutoff: str) -> list[dict]:
    """Return only eligible observations, with source rows and temporal warnings."""
    cutoff_date = parse_cutoff(cutoff)
    eligible = [row for row in events if row.get("number") == number
                and (observed := _optional_iso(row.get("sys_updated_at"))) is not None
                and observed <= cutoff_date]
    result = []
    prior: dict[str, int] = {}
    for row in sorted(eligible, key=_row_order):
        annotated = _decorate(row, cutoff_date)
        flags = set(annotated["flags"])
        for field, label in (("reassignment_count", "reassignment_counter_decreased"),
                             ("reopen_count", "reopen_counter_decreased")):
            value = _counter(row.get(field))
            if value is not None:
                if field in prior and value < prior[field]:
                    flags.add(label)
                prior[field] = value
        annotated["flags"] = sorted(flags)
        result.append(annotated)
    return result


def compare(events: list[dict], start: str, end: str) -> dict:
    """Compare endpoint membership, not every transition during the interval."""
    if parse_cutoff(start) > parse_cutoff(end):
        raise ValueError("The start timestamp must not be after the end timestamp.")
    start_rows = {row["number"]: row for row in snapshot(events, start)}
    end_rows = {row["number"]: row for row in snapshot(events, end)}
    counts = {name: 0 for name in CHANGE_TYPES}
    changes = []
    for number in sorted(start_rows.keys() | end_rows.keys()):
        before = start_rows.get(number)
        after = end_rows.get(number)
        before_bucket = before["bucket"] if before else None
        after_bucket = after["bucket"] if after else None
        if before is None:
            change = "newly_observed"
        elif before_bucket == "unresolved" and after_bucket in ("resolved", "closed"):
            change = "left_unresolved"
        elif before_bucket in ("resolved", "closed") and after_bucket == "unresolved":
            change = "returned_to_unresolved"
        elif before_bucket == after_bucket == "unresolved":
            change = "still_unresolved"
        else:
            change = "other"
        counts[change] += 1
        changes.append({
            "number": number,
            "start_bucket": before_bucket,
            "end_bucket": after_bucket,
            "start_group": before["assignment_group"] if before else None,
            "end_group": after["assignment_group"] if after else None,
            "change": change,
        })
    return {"start": start, "end": end, "counts": counts, "rows": changes}
