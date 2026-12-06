# Support Reliability Replay

**Reconstruct a reported support queue at a historical cutoff, then inspect the incident records behind it.** A local Flask app and executed notebook use 141,712 real, anonymized IT support records covering 24,918 incidents from UCI.

A support lead can review aging cases, see reported assignment and reopening counters, trace an incident's updates, compare two dates, and export the selected queue. This project focuses on maintenance and support evidence. It does not train a classifier, operate a repair workflow, or calculate software acquisition costs.

## What you can do

- Replay the latest eligible record for each incident at a chosen time.
- Filter by reported state group, priority, assignment group, and unresolved age.
- Apply a configurable review threshold, expressed in calendar hours.
- Inspect a source-linked incident timeline with ambiguity and data-quality flags.
- Compare endpoint queue membership: newly observed, still unresolved, left unresolved, or returned to unresolved.
- Export the **entire** filtered queue, including source-row references and cutoff metadata.

The app reads a bundled, checksum-pinned dataset. After installing its dependencies, it runs without API keys, cloud accounts, subscriptions, or a GPU. It binds to your computer's loopback address and does not change source records.

## Run locally

Use Python 3.12 (the verified environment). Download this repository's ZIP and extract it, or clone it:

```bash
git clone https://github.com/DrWilliams1/support-reliability-replay.git
cd support-reliability-replay
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

macOS / Linux:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open **http://127.0.0.1:5000**. Initial loading takes a few seconds while the archive is parsed. Stop the server with Ctrl+C. No database setup is needed. Use the same virtual-environment Python for all commands below.

## A measured example

At **2016-04-01 18:00**, the archive contains 9,626 incidents with an eligible recorded update:

| Reported state group | Incidents |
| --- | ---: |
| Unresolved | 1,502 |
| Resolved | 2,218 |
| Closed | 5,906 |
| Unknown or ambiguous | 0 |

Of the unresolved cases, **1,171** have at least 48 calendar hours of recorded age. Median unresolved age is **197.84 hours**. These are descriptions of this retained historical sample, not service-level compliance or company-wide performance estimates.

The notebook demonstrates a concrete failure: substituting each incident's final record for its historical record makes all 9,626 cases appear closed. That approach uses 3,726 post-cutoff records and erases the 1,502 reported unresolved cases. See [RESULTS.md](RESULTS.md) and the [executed walkthrough](notebooks/support_reliability_walkthrough.ipynb).

## Why the temporal rules matter

The source is an enriched, completed-case archive. Later resolution and closure dates often appear in earlier rows. The replay therefore selects records by `sys_updated_at`, resolves same-minute updates using `sys_mod_count`, and classifies the **recorded state**. It never uses `resolved_at` or `closed_at` to infer an earlier completion.

All 24,918 incidents eventually have a closed final row. We cannot claim this archive captures the organization's full backlog, nor that timestamp filtering proves every enriched field was available to an operator then. Timezone, working calendar, staffing, and actual service restoration evidence are absent. The adjustable 48-hour threshold is a review rule, not a contractual SLA. See [METHOD.md](METHOD.md).

## Reproduce and test

From the repository root:

```bash
python fetch_data.py
python audit_source.py
python analyze.py --output-dir results
python verify.py --output results/verification.json
```

The original ZIP is already included. `fetch_data.py` checks it locally; `--refresh` retrieves the same pinned source and refuses a checksum mismatch. `verify.py` runs behavioral and HTTP tests, verifies the source checksum, recomputes the saved analysis against an independent raw-CSV selection, and checks that the full export matches its filter.

Recorded validation: **43 passing tests**, **39 analysis reconciliation checks**, and a **1,171-row real-data export** checked against the selected queue. In-process HTTP tests verify routes, escaping, invalid inputs, and complete exports beyond the first page. Interactive browser rendering has not been verified.

For the notebook, install the optional dependencies into that same environment:

```bash
python -m pip install -r requirements-notebook.txt
python -m ipykernel install --user --name support-replay --display-name "Support Replay"
```

Open `notebooks/support_reliability_walkthrough.ipynb` in VS Code or an existing Jupyter installation and select **Support Replay**. Its saved outputs can be read directly on GitHub. Keep the full repository together: the notebook imports the project's `replay.py` and `analyze.py`; those are local files, not packages to install from PyPI.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py`, `templates/`, `static/` | Local, read-only web app |
| `replay.py` | Timestamp selection, state classification, filters, comparisons |
| `data/uci_incidents.zip` | Unmodified, compressed real source |
| `data/source_manifest.json` | Source URLs, license, size, and checksums |
| `audit_source.py`, `data/source_audit.json` | Reproducible source-quality audit |
| `analyze.py`, `results/` | Saved real-data experiment and reconciliation |
| `tests/`, `verify.py` | Synthetic edge-case fixtures and real-data checks |
| `notebooks/` | Executed explanation of the experiment and trade-offs |

## Data and concept attribution

Amaral, C., Fantinato, M., & Peres, S. (2018). *Incident management process enriched event log*. UCI Machine Learning Repository. [DOI:10.24432/C57S4H](https://doi.org/10.24432/C57S4H). Dataset licensed **CC BY 4.0**; source ZIP unchanged. Timestamp parsing, selection, and aggregates are derived in this project. See [DATA_SOURCES.md](DATA_SOURCES.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Maintenance and support concepts: Tilley, S. (2025). *Systems Analysis and Design*, 13th edition, Chapter 12. No textbook content or private case document is bundled.

Project code: MIT license. The dataset keeps its separate CC BY 4.0 license. This local portfolio app is not a hosted support service.
