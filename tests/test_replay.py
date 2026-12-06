"""Temporal correctness and measurement boundaries, using synthetic events."""

import json
from pathlib import Path
import tempfile
import unittest

from replay import (
    compare, filter_rows, incident_history, load_events, parse_cutoff,
    snapshot, source_bounds, summarize,
)
from tests.fixtures import raw, write_zip


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def events(self, *rows):
        return load_events(write_zip(Path(self.temp.name) / "synthetic.zip", rows))

    def test_loading_parses_day_first_and_preserves_source_references(self):
        events = self.events(raw(opened_at="29/2/2016 01:16",
                                 sys_updated_at="29/2/2016 01:23"),
                             raw("INC900002", assignment_group="?", category="?"))
        self.assertEqual(events[0]["opened_at"], "2016-02-29T01:16")
        self.assertEqual([e["source_row"] for e in events], [1, 2])
        self.assertEqual(events[1]["assignment_group"], "Unknown")
        self.assertEqual(events[1]["category"], "Unknown")
        self.assertIs(events[0]["active"], True)

    def test_source_bounds_count_incidents_not_events(self):
        events = self.events(raw(), raw(sys_updated_at="2/4/2016 10:00", sys_mod_count="1"))
        bounds = source_bounds(events)
        self.assertEqual(bounds, {"minimum": "2016-04-01T09:00",
                                  "maximum": "2016-04-02T10:00",
                                  "events": 2, "incidents": 1})

    def test_no_future_rows_or_backfilled_incident_existence(self):
        events = self.events(raw(), raw("INC900002", opened_at="1/4/2016 07:00",
                                        sys_updated_at="2/4/2016 09:00"))
        selected = snapshot(events, "2016-04-01T12:00")
        self.assertEqual([r["number"] for r in selected], ["INC900001"])
        self.assertTrue(all(r["sys_updated_at"] <= "2016-04-01T12:00" for r in selected))

    def test_exact_cutoff_is_inclusive(self):
        self.assertEqual(len(snapshot(self.events(raw()), "2016-04-01T09:00")), 1)

    def test_cutoff_before_first_observation_is_empty(self):
        self.assertEqual(snapshot(self.events(raw()), "2016-04-01T08:59"), [])

    def test_enriched_future_outcomes_do_not_close_eligible_record(self):
        rows = snapshot(self.events(raw(resolved_at="2/4/2016 12:00",
                                         closed_at="7/4/2016 12:00")), "2016-04-01T12:00")
        self.assertEqual(rows[0]["bucket"], "unresolved")
        self.assertEqual(rows[0]["age_hours"], 4.0)
        self.assertIn("enriched_future_resolution", rows[0]["flags"])
        self.assertIn("enriched_future_closure", rows[0]["flags"])

    def test_enrichment_flags_compare_to_observation_not_current_cutoff(self):
        row = snapshot(self.events(raw(resolved_at="1/4/2016 10:00")),
                       "2016-04-01T12:00")[0]
        self.assertIn("enriched_future_resolution", row["flags"])
        self.assertEqual(row["bucket"], "unresolved")

    def test_latest_time_takes_precedence_over_larger_older_counter(self):
        events = self.events(raw(sys_mod_count="8"),
                             raw(sys_mod_count="2", incident_state="Resolved",
                                 sys_updated_at="1/4/2016 10:00"))
        row = snapshot(events, "2016-04-01T12:00")[0]
        self.assertEqual(row["bucket"], "resolved")
        self.assertEqual(row["source_rows"], [2])

    def test_same_minute_higher_update_counter_wins(self):
        events = self.events(raw(sys_mod_count="0"),
                             raw(sys_mod_count="1", incident_state="Resolved"))
        row = snapshot(events, "2016-04-01T12:00")[0]
        self.assertEqual(row["bucket"], "resolved")
        self.assertEqual(row["source_rows"], [2])
        self.assertIn("same_minute_updates", row["flags"])

    def test_equal_latest_counter_conflict_is_not_forced_into_queue(self):
        events = self.events(raw(sys_mod_count="1"),
                             raw(sys_mod_count="1", priority="1 - Critical"))
        row = snapshot(events, "2016-04-01T12:00")[0]
        self.assertEqual(row["bucket"], "ambiguous")
        self.assertIsNone(row["age_hours"])
        self.assertEqual(row["source_rows"], [1, 2])
        summary = summarize([row])
        self.assertEqual(summary["ambiguous"], 1)
        self.assertEqual(summary["unresolved"], 0)

    def test_duplicate_winners_do_not_double_count_incident(self):
        events = self.events(raw(), raw())
        rows = snapshot(events, "2016-04-01T12:00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_rows"], [1, 2])
        self.assertEqual(rows[0]["bucket"], "unresolved")
        self.assertEqual(summarize(rows)["observed"], 1)

    def test_unfamiliar_state_remains_unknown(self):
        row = snapshot(self.events(raw(incident_state="-100")), "2016-04-01T12:00")[0]
        self.assertEqual(row["bucket"], "unknown")
        self.assertIsNone(row["age_hours"])

    def test_state_active_contradiction_is_unknown(self):
        for state, active in [("Closed", "true"), ("Active", "false"), ("Resolved", "false")]:
            with self.subTest(state=state, active=active):
                row = snapshot(self.events(raw(incident_state=state, active=active)),
                               "2016-04-01T12:00")[0]
                self.assertEqual(row["bucket"], "unknown")
                self.assertTrue(row["flags"])

    def test_resolved_and_closed_cases_are_not_ongoing_ages(self):
        events = self.events(raw(incident_state="Resolved"),
                             raw("INC900002", incident_state="Closed", active="false"))
        rows = snapshot(events, "2016-04-01T12:00")
        self.assertEqual([r["bucket"] for r in rows], ["resolved", "closed"])
        self.assertTrue(all(r["age_hours"] is None for r in rows))
        summary = summarize(rows)
        self.assertEqual(summary["age_known_unresolved"], 0)
        self.assertIsNone(summary["median_age_hours"])

    def test_missing_or_future_open_time_never_produces_negative_age(self):
        for opened in ["?", "not-a-date", "3/4/2016 08:00"]:
            with self.subTest(opened=opened):
                row = snapshot(self.events(raw(opened_at=opened)), "2016-04-01T12:00")[0]
                self.assertIsNone(row["age_hours"])
                self.assertTrue(row["flags"])

    def test_opening_after_its_observation_is_not_repaired_by_later_cutoff(self):
        row = snapshot(self.events(raw(opened_at="1/4/2016 10:00")),
                       "2016-04-01T12:00")[0]
        self.assertIsNone(row["age_hours"])
        self.assertIn("opened_after_observation", row["flags"])

    def test_later_priority_and_assignment_do_not_leak_into_earlier_view(self):
        events = self.events(raw(priority="4 - Low", assignment_group="Group 1"),
                             raw(sys_updated_at="2/4/2016 09:00", sys_mod_count="1",
                                 priority="1 - Critical", assignment_group="Group 2"))
        early = snapshot(events, "2016-04-01T12:00")[0]
        late = snapshot(events, "2016-04-02T12:00")[0]
        self.assertEqual((early["priority"], early["assignment_group"]), ("4 - Low", "Group 1"))
        self.assertEqual((late["priority"], late["assignment_group"]), ("1 - Critical", "Group 2"))

    def test_invalid_update_time_is_not_observable(self):
        events = self.events(raw(sys_updated_at="not-a-date"), raw("INC900002"))
        self.assertEqual([r["number"] for r in snapshot(events, "2016-04-01T12:00")],
                         ["INC900002"])

    def test_staleness_is_separate_from_incident_age(self):
        row = snapshot(self.events(raw()), "2016-04-01T12:00")[0]
        self.assertEqual(row["age_hours"], 4.0)
        self.assertEqual(row["stale_hours"], 3.0)

    def test_cumulative_counters_are_not_summed_across_observations(self):
        events = self.events(raw(reassignment_count="2", reopen_count="1"),
                             raw(sys_updated_at="1/4/2016 10:00", sys_mod_count="1",
                                 reassignment_count="3", reopen_count="2"))
        row = snapshot(events, "2016-04-01T12:00")[0]
        self.assertEqual(row["reassignment_count"], 3)
        self.assertEqual(row["reopen_count"], 2)
        summary = summarize([row])
        self.assertEqual(summary["reassigned_unresolved"], 1)
        self.assertEqual(summary["reopened_unresolved"], 1)

    def test_counter_reset_is_visible_in_history_without_invented_handoffs(self):
        events = self.events(raw(reassignment_count="4", reopen_count="2"),
                             raw(sys_updated_at="1/4/2016 10:00", sys_mod_count="1",
                                 reassignment_count="1", reopen_count="0"))
        history = incident_history(events, "INC900001", "2016-04-01T12:00")
        self.assertTrue(any("decreas" in flag for flag in history[-1]["flags"]))
        row = snapshot(events, "2016-04-01T12:00")[0]
        self.assertEqual(row["reassignment_count"], 1)
        self.assertEqual(row["reopen_count"], 0)

    def test_nonfinite_thresholds_and_minimum_age_are_rejected(self):
        rows = snapshot(self.events(raw()), "2016-04-01T12:00")
        for value in [-1, float("nan"), float("inf")]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    summarize(rows, threshold_hours=value)
                with self.assertRaises(ValueError):
                    filter_rows(rows, min_age=value)

    def test_threshold_boundary_and_denominator_include_unknown_age(self):
        rows = snapshot(self.events(raw(), raw("INC900002", opened_at="?")),
                        "2016-04-03T08:00")
        summary = summarize(rows, threshold_hours=48)
        self.assertEqual(summary["unresolved"], 2)
        self.assertEqual(summary["age_known_unresolved"], 1)
        self.assertEqual(summary["aged_unresolved"], 1)
        self.assertEqual(summary["median_age_hours"], 48.0)
        self.assertEqual(len(filter_rows(rows, min_age=48)), 1)
        self.assertEqual(filter_rows(rows, min_age=48.01), [])

    def test_filters_combine_exact_categories_and_bucket(self):
        rows = snapshot(self.events(raw(), raw("INC900002", assignment_group="Group 2"),
                                    raw("INC900003", incident_state="Resolved")),
                        "2016-04-01T12:00")
        selected = filter_rows(rows, priority="3 - Moderate", group="Group 1", state="unresolved")
        self.assertEqual([r["number"] for r in selected], ["INC900001"])
        self.assertEqual(len(filter_rows(rows, state="Active")), 2)
        self.assertEqual(filter_rows(rows, group="No such group"), [])

    def test_history_is_cutoff_limited_and_counter_ordered(self):
        events = self.events(raw(sys_mod_count="2"), raw(sys_mod_count="1"),
                             raw(sys_mod_count="3", sys_updated_at="2/4/2016 09:00"))
        history = incident_history(events, "INC900001", "2016-04-01T12:00")
        self.assertEqual([r["source_row"] for r in history], [2, 1])
        self.assertEqual(incident_history(events, "INC999999", "2016-04-01T12:00"), [])

    def test_endpoint_comparison_reconciles_memberships(self):
        events = self.events(
            raw("INC900001"), raw("INC900001", incident_state="Resolved", sys_mod_count="1",
                                  sys_updated_at="2/4/2016 10:00"),
            raw("INC900002", incident_state="Resolved"),
            raw("INC900002", sys_updated_at="2/4/2016 10:00", sys_mod_count="1", reopen_count="1"),
            raw("INC900003"), raw("INC900004", sys_updated_at="2/4/2016 10:00"),
            raw("INC900005", incident_state="Closed", active="false"),
        )
        result = compare(events, "2016-04-01T12:00", "2016-04-02T12:00")
        changes = {r["number"]: r["change"] for r in result["rows"]}
        self.assertEqual(changes, {"INC900001": "left_unresolved",
                                   "INC900002": "returned_to_unresolved",
                                   "INC900003": "still_unresolved",
                                   "INC900004": "newly_observed", "INC900005": "other"})
        self.assertEqual(sum(result["counts"].values()), len(result["rows"]))

    def test_reversed_comparison_is_rejected(self):
        with self.assertRaises(ValueError):
            compare(self.events(raw()), "2016-04-02T12:00", "2016-04-01T12:00")

    def test_empty_summary_has_no_invented_median(self):
        result = summarize([])
        self.assertEqual(result["observed"], 0)
        self.assertEqual(result["aged_unresolved"], 0)
        self.assertIsNone(result["median_age_hours"])

    def test_cutoff_requires_unambiguous_minute_format(self):
        self.assertEqual(parse_cutoff("2016-04-01T12:00").hour, 12)
        for value in ["tomorrow", "2016-02-30T12:00", "2016-04-01T12:00Z",
                      "2016-04-01T12:00+01:00", "2016-04-01", "2016-04-01T12:00:00"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_cutoff(value)

    def test_outputs_are_plain_json_and_do_not_mutate_history(self):
        events = self.events(raw(), raw(sys_updated_at="2/4/2016 09:00", sys_mod_count="1"))
        before = json.dumps(events, sort_keys=True)
        rows = snapshot(events, "2016-04-01T12:00")
        json.dumps({"snapshot": rows, "summary": summarize(rows),
                    "comparison": compare(events, "2016-04-01T12:00", "2016-04-02T12:00")})
        self.assertEqual(before, json.dumps(events, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
