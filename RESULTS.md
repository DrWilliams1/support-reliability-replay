# Measured replay results

These results were executed against the bundled UCI archive on December 6, 2026. They describe the supplied historical sample, not a deployed service or an improvement in real support outcomes. The source archive SHA-256 is `6294e29a311647306bfdfc85783f7df66517c197b9cd49aa5ee36ba9c525d1d6`.

## Historical snapshots

Each incident contributes one latest eligible observation. Times are source-local calendar times; no timezone or working-hours calendar is supplied.

| Cutoff | Observed incidents | Unresolved | Resolved | Closed | Unresolved aged ≥48 hours |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2016-03-15 18:00 | 4,759 | 1,793 | 2,089 | 877 | 1,301 |
| 2016-04-01 18:00 | 9,626 | 1,502 | 2,218 | 5,906 | 1,171 |
| 2016-05-01 18:00 | 17,204 | 1,218 | 1,476 | 14,510 | 1,152 |
| 2017-02-18 15:00 | 24,918 | 0 | 0 | 24,918 | 0 |

No unknown or ambiguous selected states occur at these four cutoffs. Such cases are handled explicitly and covered by synthetic behavioral tests. The source does contain unknown and inconsistent historical records; absence in these selected snapshots does not mean the entire source is clean.

At the default cutoff, all 1,502 unresolved cases have a usable opening time. Their median elapsed age is **197.84 calendar hours**. Of those unresolved cases, 882 have a positive recorded reassignment counter and 20 have a positive reopen counter. These are incident counts based on current cumulative values, not sums of events or measures of first-contact resolution.

All incidents have a closed final record in this sample. Consequently, its final zero unresolved count does not establish that the real organization had no open work. Sampling and extraction coverage are not sufficient to estimate the complete operational backlog or unbiased resolution performance.

## Review-threshold sensitivity

The rule is `unresolved AND valid age >= threshold`. It is a configurable review rule, not a source SLA or an assertion that an SLA was breached.

| Calendar-hour threshold | Cases flagged at 2016-04-01 18:00 |
| ---: | ---: |
| 4 | 1,420 |
| 24 | 1,291 |
| 48 | 1,171 |
| 72 | 1,059 |
| 168 | 805 |

Higher thresholds reduce the review list as expected. The experiment does not identify the economically optimal threshold; that decision requires actual staffing capacity, business impact, contractual definitions, and follow-up outcomes.

## Endpoint comparison

Between March 31 at 18:00 and April 1 at 18:00:

| Endpoint membership | Incidents |
| --- | ---: |
| Newly observed at the end | 452 |
| Unresolved at start, resolved/closed at end | 184 |
| Resolved/closed at start, unresolved at end | 0 |
| Unresolved at both endpoints | 1,291 |
| Other endpoint combinations | 7,699 |
| **Union of observed incidents** | **9,626** |

These are endpoint memberships. They do not count every transition between the endpoints; “newly observed” does not prove the actual opening time, and a return to unresolved is not proof of a particular business cause.

## Why historical cutoff handling matters

For the same 9,626-incident default cohort, replacing historical observations with each incident's eventual final row would introduce **3,726 observations after the cutoff**. It would report **0 unresolved incidents**, versus **1,502** using eligible observations. Reported states differ for 3,720 incidents, assignment groups for 475, and priority for 15.

This deliberately invalid alternative illustrates future-data leakage. It is not a model-quality comparison or proof that a support intervention works.

The source's first record, incident `INC0000045`, provides a concrete trace. At `2016-02-29T06:00`, source record 1 still reports `New`; the replay retains an unresolved age of 4.7333 hours. The record already contains later resolution and closure values introduced by enrichment. They are flagged and never used to infer that the incident had completed by that cutoff.

## Validation actually run

- **43 behavioral tests passed:** 30 core tests and 13 in-process Flask HTTP tests. They exercise future exclusion, counter ordering, ambiguous ties, invalid dates, unknown states, cumulative counters, reopening endpoints, validation errors, HTML escaping, CSV formula neutralization, and export pagination parity.
- **39 analysis reconciliation checks passed:** an independent raw-CSV selector confirms the incident cohort and winning source records at four cutoffs; checks also reconcile bucket totals, aging eligibility, threshold sensitivity, and endpoint sets.
- The source checksum matched and the saved analysis was reproduced exactly.
- The real-data CSV export contained all **1,171** cases meeting the default 48-hour age filter, matching the full filtered cohort rather than the displayed page.
- **Seven notebook code cells executed** sequentially through IPython's in-process shell, with 15 saved output blocks, and the resulting notebook passed `nbformat` validation. Socket-based Jupyter kernel startup was unavailable in the verification environment. The notebook uses ordinary Python/IPython cells and includes standard local notebook setup instructions.

Interactive browser rendering and a production deployment were not tested. HTTP tests exercise the application and its generated HTML, not visual layout in a browser.

## Reproduce

From the project root, after installing `requirements.txt`:

```bash
python analyze.py
python verify.py --output results/verification.json
```

`analyze.py` writes deterministic JSON and CSV analysis files. To compare a fresh run without replacing saved results:

```bash
python analyze.py --output-dir fresh_results
```

The notebook is `notebooks/support_reliability_walkthrough.ipynb`. Detailed machine-readable evidence is in `results/replay_summary.json`, `results/verification.json`, and `data/source_audit.json`.
