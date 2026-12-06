"""Local, read-only interface for the UCI incident history replay."""
from __future__ import annotations

import csv
import io
import math
from pathlib import Path
from urllib.parse import urlencode

from flask import Flask, Response, abort, render_template, request

from replay import (DATA_PATH, compare, filter_rows, incident_history, load_events,
                    parse_cutoff, snapshot, source_bounds, summarize)

ROOT = Path(__file__).resolve().parent
DEFAULT_CUTOFF = "2016-04-01T18:00"
BUCKETS = ("unresolved", "resolved", "closed", "unknown", "ambiguous")
PAGE_SIZE = 100


def create_app(data_path=None):
    app = Flask(__name__)
    events = load_events(Path(data_path) if data_path else DATA_PATH)
    bounds = source_bounds(events)
    default = min(max(DEFAULT_CUTOFF, bounds["minimum"]), bounds["maximum"])

    def cutoff_arg(name, fallback):
        value = request.args.get(name, fallback)
        parse_cutoff(value)
        if not bounds["minimum"] <= value <= bounds["maximum"]:
            raise ValueError("Choose a time within the recorded update range.")
        return value

    def number_arg(name, default_value, lower=0.0):
        value = float(request.args.get(name, default_value))
        if not math.isfinite(value) or value < lower or value > 87600:
            raise ValueError(f"{name} must be between {lower:g} and 87600 hours.")
        return value

    def page_arg():
        value = int(request.args.get("page", 1))
        if value < 1:
            raise ValueError("Page must be a positive integer.")
        return value

    def selection():
        cutoff = cutoff_arg("cutoff", default)
        threshold = number_arg("threshold", 48, 0.01)
        min_age = number_arg("min_age", 0)
        state = request.args.get("state", "unresolved")
        if state and state not in BUCKETS:
            raise ValueError("Choose one of the available reported-state groups.")
        all_rows = snapshot(events, cutoff)
        priority, group = request.args.get("priority", ""), request.args.get("group", "")
        rows = filter_rows(all_rows, priority=priority, group=group, state=state, min_age=min_age)
        rows = sorted(rows, key=lambda r: (-(r["age_hours"] if r["age_hours"] is not None else -1), r["number"]))
        options = dict(cutoff=cutoff, threshold=threshold, min_age=min_age, state=state, priority=priority, group=group)
        return rows, all_rows, options

    @app.context_processor
    def common():
        return {"bounds": bounds, "buckets": BUCKETS, "default_cutoff": default}

    @app.template_filter("hours")
    def hours(value):
        return "—" if value is None else f"{value:,.1f}"

    @app.template_filter("count")
    def count(value):
        return f"{value:,}"

    @app.errorhandler(ValueError)
    def bad_input(error):
        return render_template("error.html", code=400, message=str(error)), 400

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", code=404, message="No incident evidence is available for that selection."), 404

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        return response

    @app.get("/")
    def index():
        rows, all_rows, options = selection()
        page = page_arg()
        offset = (page - 1) * PAGE_SIZE
        group_counts = {}
        for row in rows:
            if row["bucket"] == "unresolved":
                group_counts[row["assignment_group"]] = group_counts.get(row["assignment_group"], 0) + 1
        groups = sorted(group_counts.items(), key=lambda x: (-x[1], x[0]))[:8]
        maximum = max(group_counts.values(), default=1)
        query = urlencode(options)
        return render_template("index.html", rows=rows[offset:offset + PAGE_SIZE], total=len(rows),
                               summary=summarize(rows, options["threshold"]), observed=len(all_rows),
                               options=options, page=page, page_size=PAGE_SIZE, query=query,
                               group_counts=groups, maximum=maximum,
                               priorities=sorted({r["priority"] for r in all_rows}),
                               groups=sorted({r["assignment_group"] for r in all_rows}))

    @app.get("/incident/<number>")
    def incident(number):
        cutoff = cutoff_arg("cutoff", default)
        history = incident_history(events, number, cutoff)
        if not history:
            abort(404)
        selected = snapshot(history, cutoff)[0]
        return render_template("incident.html", number=number, cutoff=cutoff, history=history,
                               selected=selected, query=urlencode({"cutoff": cutoff}))

    @app.get("/compare")
    def comparison():
        start = cutoff_arg("start", min(max("2016-03-31T18:00", bounds["minimum"]), bounds["maximum"]))
        end = cutoff_arg("end", default)
        result = compare(events, start, end)
        page = page_arg()
        return render_template("compare.html", result=result, page=page, page_size=PAGE_SIZE,
                               rows=result["rows"][(page - 1) * PAGE_SIZE:page * PAGE_SIZE],
                               query=urlencode({"start": start, "end": end}))

    @app.get("/export.csv")
    def export():
        rows, _, options = selection()
        fields = ["number", "cutoff", "threshold_hours", "bucket", "incident_state", "priority",
                  "assignment_group", "category", "opened_at", "sys_updated_at", "age_hours",
                  "stale_hours", "reassignment_count", "reopen_count", "source_rows", "flags"]
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            record = {key: row.get(key) for key in fields}
            record.update(cutoff=options["cutoff"], threshold_hours=options["threshold"],
                          source_rows=";".join(map(str, row["source_rows"])), flags=";".join(row["flags"]))
            # Keep spreadsheet clients from interpreting unexpected source strings as formulas.
            record = {key: "'" + value if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
                      for key, value in record.items()}
            writer.writerow(record)
        return Response(stream.getvalue(), mimetype="text/csv", headers={"Content-Disposition": 'attachment; filename="observed-support-queue.csv"'})

    @app.get("/method")
    def method():
        return render_template("method.html")

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
