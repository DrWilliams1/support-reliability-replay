# Data provenance

This project uses **real, anonymized support records**, not generated incidents. The bundled archive is the unmodified download from UCI's *Incident management process enriched event log*, dataset 498. The publisher describes an IT company's ServiceNow audit records enriched from a related database; free-text fields were omitted and identifying values anonymized.

**Attribution:** Amaral, C., Fantinato, M., & Peres, S. (2018). *Incident management process enriched event log* [Dataset]. UCI Machine Learning Repository. [doi:10.24432/C57S4H](https://doi.org/10.24432/C57S4H).

- [Dataset page and variable descriptions](https://archive.ics.uci.edu/dataset/498/incident+management+process+enriched+event+log)
- [Original ZIP download](https://archive.ics.uci.edu/static/public/498/incident%2Bmanagement%2Bprocess%2Benriched%2Bevent%2Blog.zip)
- [Creative Commons Attribution 4.0 International license](https://creativecommons.org/licenses/by/4.0/)

The dataset license is **CC BY 4.0**, separate from the code license. Preserve this attribution when sharing the original data or derived exports. No affiliation with or endorsement by the authors, UCI, or ServiceNow is implied.

## Pinned source

The snapshot was retrieved on **December 6, 2026**. The source donation date is July 13, 2019; the citation year is 2018. Neither date is the observation period.

| Item | Value |
| --- | --- |
| Source rows | 141,712 |
| Unique incidents | 24,918 |
| Columns | 36 |
| Recorded update range | February 29, 2016 at 01:23 through February 18, 2017 at 15:00 |
| ZIP size | 2,400,214 bytes |
| ZIP SHA-256 | `6294e29a311647306bfdfc85783f7df66517c197b9cd49aa5ee36ba9c525d1d6` |
| CSV size | 46,212,397 bytes |
| CSV SHA-256 | `fd184bbfd62329cfe093e99da2ea7071905f2ead91900b448eb2635870821bef` |

`data/source_manifest.json` records the machine-readable provenance. `data/source_audit.json` contains independently recomputable source counts. Run `python audit_source.py` to regenerate it. Run `python fetch_data.py` to verify the bundled archive, or add `--refresh` to restore the exact pinned download. A changed checksum is rejected; existing data is preserved.

## What was changed

The archive is stored byte-for-byte as downloaded. The application reads the CSV, parses day-first dates, treats `?` and empty fields as unknown, and derives replay states and review indicators. No incidents, ticket narratives, operational costs, or real-world outcomes have been invented. Small synthetic fixtures used by tests exercise edge cases and are not included in measured real-data results.

All dates retain the source's wall-clock values. The source provides no timezone and only minute-level timestamp precision. These timestamps are not labeled UTC and are not converted to a user's local timezone.

## Important findings from this snapshot

- Every incident's final recorded state is `Closed`. This is a completed-case archive. The replay shows the observed queue **within those retained cases**, not the company's complete historical workload or a representative population estimate.
- `resolved_at` is later than its own row's update time in **87,471 rows**; `closed_at` is later in **116,726 rows**. Enriched eventual outcome fields must not be used to infer what was known earlier. This is a leakage risk for an as-of analysis, not application-generated prediction.
- There are **13,627** incident/update-time tie groups, containing **27,745** rows. Every group has different modification counters. Selecting the greatest `sys_mod_count` resolves the latest row at minute precision in this snapshot; no conflicting greatest-counter rows were found. Other data may not have this property, so conflicting ties still require explicit handling.
- The raw state `-100` appears in **5 rows** and is not assigned a guessed meaning. Five rows have an opening timestamp later than their own update timestamp; their elapsed age cannot be treated as valid at that update.
- `Resolved` generally still has `active=true`: **25,750** such rows, plus **1** `Resolved` row with `active=false`. State and active flag therefore cannot be substituted for one another. Resolved and closed cases are separate states in the replay.
- Chronological reassignment and reopen counters do not decrease. The modification counter decreases on **5** consecutive-row transitions. Counters are cumulative, and summing values over a case's history would double-count changes.
- `resolved_at` is missing in **3,141 rows**, and system creation time is missing in **53,076 rows**. Missing means unknown, not zero.

These findings come from the bundled file, not from inferred real-world service performance. The file has neither contractual SLA definitions nor business calendars, restoration evidence, staff capacity, satisfaction responses, or uptime measurements. A configurable calendar-hour threshold is a review rule; it does not prove a contractual breach, first-contact resolution, staff productivity, service availability, or actual time spent working.

The app's methodology explains how reported states and queue comparisons are constructed. Any exported analysis should retain its cutoff and scope information because a result without those details is easy to misinterpret.
