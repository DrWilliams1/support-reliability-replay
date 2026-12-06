"""HTTP behavior against an isolated synthetic ZIP; no running server required."""

import csv
import io
from pathlib import Path
import tempfile
import unittest

from app import create_app
from tests.fixtures import raw, web_rows, write_zip


class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = write_zip(Path(self.temp.name) / "synthetic.zip", web_rows())
        self.app = create_app(data_path=self.path)
        self.app.config.update(TESTING=True)
        self.client = self.app.test_client()
        self.query = {"cutoff": "2016-04-02T12:00", "threshold": "24"}

    def get(self, path="/", **extra):
        return self.client.get(path, query_string={**self.query, **extra})

    def csv_rows(self, **extra):
        response = self.get("/export.csv", **extra)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        return list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))

    def test_snapshot_and_method_pages_are_available(self):
        self.assertEqual(self.get().status_code, 200)
        response = self.client.get("/method")
        self.assertEqual(response.status_code, 200)
        self.assertIn("UCI", response.get_data(as_text=True))

    def test_bad_date_and_out_of_bounds_date_return_400(self):
        for cutoff in ["yesterday", "2016-04-01T12:00Z", "2010-01-01T12:00"]:
            with self.subTest(cutoff=cutoff):
                self.assertEqual(self.get(cutoff=cutoff).status_code, 400)

    def test_invalid_numeric_controls_return_400(self):
        for parameter, value in [("min_age", "-1"), ("min_age", "nan"),
                                 ("threshold", "0"), ("threshold", "inf"),
                                 ("threshold", "87601"), ("page", "0"),
                                 ("page", "1.5"), ("state", "not-a-state")]:
            with self.subTest(parameter=parameter, value=value):
                self.assertEqual(self.get(**{parameter: value}).status_code, 400)

    def test_incident_history_excludes_future_observations(self):
        response = self.get("/incident/INC910000")
        self.assertEqual(response.status_code, 200)
        self.assertIn("INC910000", response.get_data(as_text=True))
        self.assertEqual(self.get("/incident/INC910002").status_code, 404)

    def test_unknown_incident_is_404(self):
        self.assertEqual(self.get("/incident/INC999999").status_code, 404)

    def test_filtered_export_carries_cutoff_and_review_rule(self):
        rows = self.csv_rows(priority="1 - Critical", group="Group 2", state="unresolved")
        self.assertEqual([r["number"] for r in rows], ["INC910000"])
        self.assertEqual(rows[0]["cutoff"], self.query["cutoff"])
        self.assertEqual(float(rows[0]["threshold_hours"]), 24.0)
        self.assertEqual(rows[0]["bucket"], "unresolved")
        self.assertTrue(rows[0]["source_rows"])

    def test_export_contains_entire_filtered_queue_not_current_page(self):
        rows = self.csv_rows(state="unresolved", page="2")
        self.assertEqual(len(rows), 106)
        self.assertEqual(len({r["number"] for r in rows}), 106)
        self.assertEqual(self.get(page="2").status_code, 200)

    def test_unknown_filter_value_yields_empty_export(self):
        self.assertEqual(self.csv_rows(group="No such group"), [])

    def test_age_filter_excludes_resolved_cases_and_uses_calendar_hours(self):
        rows = self.csv_rows(min_age="28")
        self.assertEqual(len(rows), 106)
        self.assertTrue(all(float(r["age_hours"]) == 28 for r in rows))
        self.assertEqual(self.csv_rows(min_age="28.01"), [])

    def test_comparison_accepts_ordered_dates_and_rejects_reverse(self):
        params = {"start": "2016-04-01T12:00", "end": "2016-04-02T12:00"}
        response = self.client.get("/compare", query_string=params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/compare", query_string={
            "start": params["end"], "end": params["start"]}).status_code, 400)

    def test_query_text_is_not_rendered_as_executable_html(self):
        response = self.get(group='<script>alert("x")</script>')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('<script>alert("x")</script>', response.get_data(as_text=True))

    def test_incident_output_escapes_source_assignment_text(self):
        injected = '<script>alert("fixture")</script>'
        path = write_zip(Path(self.temp.name) / "html.zip", [
            raw(assignment_group=injected), raw("INC900002", sys_updated_at="3/4/2016 12:00")])
        client = create_app(data_path=path).test_client()
        response = client.get("/incident/INC900001", query_string=self.query)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(injected, response.get_data(as_text=True))
        self.assertIn("&lt;script&gt;", response.get_data(as_text=True))

    def test_export_neutralizes_formula_like_source_text(self):
        path = write_zip(Path(self.temp.name) / "formula.zip", [
            raw(assignment_group="=1+1"), raw("INC900002", sys_updated_at="3/4/2016 12:00")])
        client = create_app(data_path=path).test_client()
        response = client.get("/export.csv", query_string=self.query)
        self.assertEqual(response.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(rows[0]["assignment_group"], "'=1+1")


if __name__ == "__main__":
    unittest.main()
