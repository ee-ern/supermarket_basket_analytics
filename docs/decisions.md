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
- **Result on the real data (2026-12-01):** 38,765 rows → 38,006 rows;
  total quantity stays 38,765, so no purchase is lost. Quantities: 37,274
  rows ×1, 706 ×2, 25 ×3, 1 ×4. **205 baskets now hold a single distinct
  item** (all their rows were repeats of one item); every raw basket had at
  least 2 rows, so this is a direct effect of the policy. Under `keep`
  these baskets would look like 2-item baskets and inflate basket sizes.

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

## D5 — Item name standardisation rule

- **Date:** 2026-12-01 · **Status:** Accepted
- **Context:** Item names have inconsistent case (`Instant food
  products`, `UHT-milk`) and stray spaces (`cream cheese `,
  `roll products `).
- **Options:** (1) leave names as-is; (2) trim + lower-case + collapse
  inner spaces; (3) also merge synonyms with a manual mapping table
  (e.g. `rolls/buns` vs `roll products`).
- **Decision:** Option 2, applied *before* duplicate detection.
- **Why:** Fixes every formatting inconsistency without guessing meaning.
  Option 3 would need domain knowledge the dataset does not provide:
  `rolls/buns` and `roll products` may be different product groups.
- **Result on the real data:** 823 rows changed, from 4 spellings
  (exported to `outputs/exports/item_name_mapping.csv`). Unique items:
  **167 before and 167 after** — the inconsistencies were formatting only;
  no two items were merged. Standardising still matters: it prevents
  future data (e.g. `Whole Milk`) from splitting one item in two.
- **Consequences / limitations:** Synonyms and near-duplicates are not
  detected; a fuzzy-matching review is possible future work.

## D6 — Load every value as text

- **Date:** 2026-12-01 · **Status:** Accepted
- **Context:** By default pandas converts `1001` to an integer and turns
  strings such as `NA`, `null` or empty cells into missing values while
  reading the file.
- **Decision:** `DataLoader` reads with `dtype=str, keep_default_na=False`;
  only `DataCleaner` interprets values.
- **Why:** Separates responsibilities (loader = structure, cleaner =
  meaning), keeps the raw values inspectable, and means every rejected
  value is counted in the `CleaningReport` instead of being silently
  converted.
- **Consequences:** The cleaner must handle blanks and type conversion
  itself, which adds code but makes every rule explicit and testable.

<!-- Template for new entries:
## Dn — Title
- **Date:** · **Status:**
- **Context:**
- **Options:**
- **Decision:**
- **Why:**
- **Consequences / limitations:**
-->
