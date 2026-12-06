# Replay methodology

## Decision supported

The app helps a support reviewer ask which retained incidents were reported unresolved at a chosen cutoff, where they were assigned, and which records warrant closer review. It produces traceable review evidence; it does not automate staff performance assessment or claim operational service levels.

## Input and unit of analysis

The source is UCI dataset 498: an anonymized event log from one IT company's ServiceNow instance, enriched from its related database. One CSV record is an observation, not an independent incident. The app retains one selected observation per incident. Its audit covers the original 141,712 records; the 24,918 retained cases all eventually close.

Source dates are parsed day-first, with minute precision and no invented timezone. `?` and empty fields are unknown. CSV record numbers start at one after the header. The bundled archive is unchanged; its SHA-256 is pinned in the manifest and verification code.

## Cutoff and ordering

1. An observation is eligible only when its usable `sys_updated_at` is at or before the requested cutoff.
2. For each incident, find the greatest eligible update time.
3. Within that minute, use the greatest `sys_mod_count` as the update-order tie-break. Missing counters sort below known counters. Same-minute updates are flagged.
4. Equal highest-version records that disagree on state, active flag, priority, group, category, opening time, reassignment count, or reopen count produce an **ambiguous** snapshot. A lowest-source-row representative supplies traceability only; no unresolved age is measured from it.
5. Equal duplicated records do not create extra incidents. Their row references remain available.

There are no conflicting highest-counter ties in the pinned source, although synthetic tests exercise that failure mode. Five chronological modification-counter decreases exist; the update timestamp remains the primary ordering key. A decreasing version across different minutes does not move an observation backward in time.

## State groups

| Group | Rule |
| --- | --- |
| Unresolved | New, Active, Awaiting User Info, Awaiting Vendor, Awaiting Problem, Awaiting Evidence |
| Resolved | Reported state Resolved; distinct from Closed |
| Closed | Reported state Closed |
| Unknown | Unrecognized state, or known state conflicting with the expected active flag |
| Ambiguous | Conflicting latest observations with equal timestamp and modification counter |

The operational consistency rule expects `active=false` for Closed and `active=true` for the recognized nonclosed states. This is an explicit conservative classification rule based on the dominant pattern, not an authoritative claim about every ServiceNow configuration. One source row reports Resolved with `active=false`; it is flagged unknown. A missing active flag is flagged but does not discard a recognized state. The undocumented `-100` state is not assigned a guessed meaning.

## Enrichment and leakage

There are 87,471 observations with a `resolved_at` later than their own update time and 116,726 with a later `closed_at`. These dates are retained by the Python loader only for auditing and warning flags. They never establish completion, resolution duration, or restoration time. The web timeline omits their values.

A cutoff never borrows a missing value from a later observation. Even so, timestamp selection is a replay of the supplied enriched records, not forensic proof of what an operator knew then. Other retrospectively enriched fields may still limit that interpretation. No predictive model is trained or scored.

## Measures and denominators

- **Observed:** unique incidents with at least one eligible observation, within the active filters.
- **Unresolved age:** cutoff minus the selected opening timestamp, in calendar hours, only for unresolved cases. Missing opening times, opening after the cutoff, or opening after that row's update time yield unknown age.
- **Median age:** median among unresolved cases with known age. The app separately displays that denominator.
- **At or above review age:** known unresolved age greater than or equal to the selected threshold. The default is 48 hours; this is a user rule, not the dataset's SLA.
- **Time since update:** cutoff minus the selected update time. This measures record freshness, not time to first response or work effort.
- **Reassigned / reopened unresolved:** number of selected unresolved cases whose respective cumulative counter exceeds zero. The counters are never summed across observations; zero reassignment does not prove first-contact resolution.
- **Evidence flags:** number of selected incidents with at least one flag, including enriched future outcomes and same-minute ordering. A flag is not itself a proven operational failure.

Completed cases are not mixed into ongoing-age statistics. The app deliberately does not estimate mean time to resolution: selected completed cases, enriched outcome dates, unknown restoration semantics, and retention boundaries would make an unqualified number misleading.

## Two-date comparison

Take independently constructed snapshots at the start and end. Each incident in their union receives exactly one endpoint class:

| Class | Endpoint condition |
| --- | --- |
| Newly observed | No eligible start observation; an eligible end observation exists |
| Left unresolved | Start unresolved; end resolved or closed |
| Returned to unresolved | Start resolved or closed; end unresolved |
| Still unresolved | Unresolved at both endpoints |
| Other | All remaining combinations |

These categories reconcile to the union of observed incidents. They are not counts of all transitions during the interval; a case can change multiple times between cutoffs. Newly observed is not necessarily newly opened, and returned to unresolved does not prove a particular reopening event. Unknown or ambiguous states remain outside the defined unresolved transitions.

## Interface and exports

The default view selects unresolved cases. A blank state filter includes all groups. Priority and assignment filters match exact labels; minimum age greater than zero requires usable unresolved age. Selection cards and the top-eight assignment-group bars use the full filtered cohort; the table displays 100 cases per page. Exports include every filtered case, not only that page.

CSV rows preserve cutoff, review threshold, selected source row references, and flags. Calendar-hour thresholds should travel with the export. Potential spreadsheet-formula prefixes in source strings are neutralized; the original source remains available in the ZIP.

## Reproduction and trade-offs

The core uses Python's standard library. Flask provides a small local interface. Parsing the full compressed source once uses more memory than a database query, but avoids a separate import step, migration, or service. This is appropriate for a fixed 141,712-record portfolio dataset. Larger live histories would need indexed storage, explicit event schemas, access controls, and a verified ingestion contract.

The saved experiment covers four cutoffs, threshold sensitivity, priority slices, an endpoint comparison, and a deliberately incorrect final-record baseline. A second selection implementation reads raw CSV to reconcile source-row choices. The test fixtures exercise future observations, invalid dates, same-minute updates, conflicts, duplicate versions, reopened states, counter decreases, filter boundaries, escaping, error responses, and full exports across pagination.

Validation includes actual Python execution and in-process HTTP requests. It does not include a visual browser pass or a live deployment. This read-only local app has no authentication or production hosting configuration.

## Measures requiring additional evidence

Availability needs service monitoring and a defined service window. First-contact resolution needs contact/escalation semantics. Staff productivity needs effort and staffing records. Change failure needs change and rollback records. Patch compliance, backup success, satisfaction, and financial benefit need their respective authoritative sources. None is inferred from this incident archive.
