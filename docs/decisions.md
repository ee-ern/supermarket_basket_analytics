# Decision Log

Each entry records a design choice, the alternatives considered, and why
this option was chosen. These feed directly into the report's design,
data-preparation and critical-reflection sections.

Status: **Accepted** (in use), **Proposed** (planned, not yet built),
**Superseded** (replaced by a later decision; keep it, it shows how the
design evolved).

---

## D1 — Handling repeated member-date-item rows

- **Date:** 2026-11-26 · **Status:** Accepted
- **Context:** 759 of 38,765 raw rows repeat an earlier
  (Member_number, Date, itemDescription) combination. The dataset has no
  quantity or timestamp, so a repeat could be a data-entry duplicate or a
  genuine second unit of the same item.
- **Options:**
  1. `drop` — keep the first row only. Simple, but loses a real purchase
     if the repeat was genuine.
  2. `keep` — leave repeats as separate rows. Preserves data, but breaks
     a natural primary key on (basket, item) and double-counts the item in
     co-occurrence analysis.
  3. `aggregate_quantity` — collapse repeats into one row with a
     `quantity` count.
- **Decision:** Option 3, configurable via `cleaning.duplicate_policy`.
- **Why:** No information is lost (quantity can be ignored to get the
  `drop` result), `(transaction_id, item_id)` stays a valid primary key,
  and item-pair analysis counts presence, not repetition.
- **Consequences / limitations:** The interpretation "repeat = quantity"
  is an assumption that cannot be verified from this data.

## D2 — Layered project structure

- **Date:** 2026-12-01 · **Status:** Accepted
- **Context:** The system needs loading, cleaning, SQL, analytics, an
  algorithm, charts, exports and a menu. A flat `src/` folder mixes these.
- **Options:** flat modules; layered packages.
- **Decision:** Packages by layer: `ui` → `services` / `algorithms` →
  `db` (repository) → SQLite, with `core` (config, logging, exceptions)
  and `data` (loading, cleaning) beside them.
- **Why:** Each layer depends only on the one below, so it can be tested
  alone (e.g. services against an in-memory database). Only
  `db/basket_repository.py` contains SQL, so schema changes stay in one
  place.
- **Consequences:** More folders and imports to manage for a small project.

## D3 — SQLite as the database

- **Date:** 2026-12-01 · **Status:** Proposed
- **Options:** SQLite, MySQL, PostgreSQL.
- **Decision:** SQLite through Python's built-in `sqlite3`.
- **Why:** Zero setup, single-file database that can be submitted, fast
  enough for ~38k rows, and supports foreign keys and indexes.
- **Consequences / limitations:** Single writer, no user management;
  PostgreSQL would be the choice for concurrent multi-store use.

## D4 — Command-line menu as the interface

- **Date:** 2026-12-01 · **Status:** Proposed
- **Options:** CLI menu, Jupyter Notebook, Tkinter GUI, Streamlit.
- **Decision:** CLI menu.
- **Why:** Works on any Python version (Streamlit support for Python
  3.15 is uncertain), easy to test, keeps effort on the marked areas
  (OOP, SQL, algorithms).
- **Consequences / limitations:** Less visual for non-technical staff;
  charts are saved as PNG files rather than shown interactively.

<!-- Template for new entries:
## Dn — Title
- **Date:** · **Status:**
- **Context:**
- **Options:**
- **Decision:**
- **Why:**
- **Consequences / limitations:**
-->
