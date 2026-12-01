# AI Use Log

Assessment AI level: **AI Collaboration**. AI may help with specific tasks
(writing code, drafting text, refining work) provided all AI output is
critically evaluated and modified. This log is the evidence for report
section 8.

For each entry, record what you asked, what you used, and — most
importantly — how you checked, changed or rejected the output.

| Date | Tool | Task | What was used | How I checked / what I changed or rejected |
| --- | --- | --- | --- | --- |
| 2026-11-26 | Claude | Project planning from the brief and rubric | Phased to-do list; dataset profiling (759 duplicates, inconsistent item names, 14,963 baskets) | Re-ran the profiling myself in pandas to confirm the figures; |
| 2026-11-26 | Claude | `ConfigManager`, `ActivityLogger`, config/logging tests | Draft classes and tests | Read every line; ran `pytest`; |
| 2026-12-01 | Claude | Layered restructure, `conftest.py` fixtures, CI, `decisions.md`; removal of redundant files | Folder structure, fixtures, CI workflow, decision entries D1–D4 | |
| 2026-12-01 | Claude | Phase 2: `DataLoader`, `DataCleaner`, `CleaningReport`, 43 tests | Draft classes and tests; real-data counts for D1, D5, D6 | |
