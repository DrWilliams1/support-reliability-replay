"""Small, explicitly synthetic incident histories for isolated tests."""

import csv
import io
import zipfile


COLUMNS = (
    "number incident_state active reassignment_count reopen_count sys_mod_count made_sla "
    "caller_id opened_by opened_at sys_created_by sys_created_at sys_updated_by "
    "sys_updated_at contact_type location category subcategory u_symptom cmdb_ci "
    "impact urgency priority assignment_group assigned_to knowledge "
    "u_priority_confirmation notify problem_id rfc vendor caused_by closed_code "
    "resolved_by resolved_at closed_at"
).split()


def raw(number="INC900001", **changes):
    row = dict.fromkeys(COLUMNS, "?")
    row.update(
        number=number, incident_state="Active", active="true",
        reassignment_count="0", reopen_count="0", sys_mod_count="0",
        made_sla="true", opened_at="1/4/2016 08:00",
        sys_updated_at="1/4/2016 09:00", priority="3 - Moderate",
        assignment_group="Group 1", category="Category 1",
    )
    row.update(changes)
    return row


def write_zip(path, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("incident_event_log.csv", stream.getvalue())
    return path


def web_rows():
    # More than one page. All IDs and operational values below are synthetic.
    rows = [raw(f"INC9{i:05d}") for i in range(105)]
    rows += [
        raw("INC910000", priority="1 - Critical", assignment_group="Group 2"),
        raw("INC910001", incident_state="Resolved", sys_mod_count="1",
            sys_updated_at="2/4/2016 12:00"),
        raw("INC910002", incident_state="Closed", active="false",
            sys_updated_at="3/4/2016 12:00", sys_mod_count="2"),
    ]
    return rows
