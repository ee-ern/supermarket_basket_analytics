# Supermarket Basket Data Management and AI-Ready Analytics System

Coursework project for **WM9QF-15: Programming for Artificial Intelligence**.

A Python application that loads, validates and cleans supermarket basket data,
stores it in a normalised SQLite database, and lets you query, filter, edit,
analyse, chart and export it from a web dashboard. An item co-occurrence graph
powers "customers who bought this also bought…" recommendations ranked by lift,
confidence or count.

Nothing is tied to one dataset: column names, date format, file paths and
ranking sizes come from `config/config.yaml`, and every analysis and chart is
computed from whatever is currently in the database.

## Setup (macOS, VS Code)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Select `.venv` as the interpreter in VS Code (`Cmd+Shift+P` → `Python: Select Interpreter`).
SQLite 3.37 or newer is required (check with
`python -c "import sqlite3; print(sqlite3.sqlite_version)"`).

## Run

```bash
python src/main.py
```

The dashboard opens in your browser at http://localhost:8501. Stop it with
`Ctrl+C` in the terminal. On the first start the database is empty, so it is
filled automatically from the CSV set in `config.yaml`.

### Dashboard pages

| Page | What it does |
|------|--------------|
| Overview | Headline numbers, monthly trend, top items and automatic key findings |
| Filter & analyse | Member, item text, date range, year, month and basket size (combined with AND); summary, top items in the selection, CSV download |
| Search records (SQL) | Parameterised SQL search by member, item and date range |
| Manage baskets | Choose a member and basket; add baskets and items, edit quantities, remove items, delete (with confirmation) |
| Items & members | Most/least purchased items, most active members, purchases per member, common pairs, "also bought" |
| Trends | Baskets per month and weekday, basket size distribution, busiest days |
| Recommendations | Co-occurrence graph: top-k recommendations (heap) by lift / confidence / count, strongest pairs, centrality, related items (BFS) |
| SQL queries | Six example queries with their SQL, or your own query (read-only) |
| Charts & exports | Six PNG charts and a multi-sheet Excel report |
| Load data | Preview and reload the CSV set in config.yaml; shows the cleaning report and fixed item names |

Every page visit, change, search, filter and download is logged to
`outputs/logs/activity.log`.

## How changes are saved

Every add, update and delete is written to the SQLite file
`data/processed/supermarket_baskets.db` inside a transaction, so it is kept
after the program closes. Every analysis, chart, recommendation and export
reads from that database, and the analytics and the co-occurrence graph reload
automatically after a change, so results always include your edits.

Loading data again (*Load data* page) **replaces** the database with the CSV
and therefore removes manual edits.

## Test

```bash
pytest                 # all tests, including the dashboard (run headlessly)
pytest --cov           # with coverage report
```

Tests use a 16-row sample CSV (`tests/fixtures/sample_baskets.csv`) whose
expected results are worked out by hand, plus cross-checks against
independent calculations (SQL vs pandas, the graph vs networkx).

## Configuration (`config/config.yaml`)

| Section | Settings |
|---------|----------|
| `paths` | dataset, cleaned CSV, database, schema folder, charts, exports, log file |
| `dataset.columns` | which CSV header holds the member, date and item |
| `cleaning` | date format; duplicate policy: `aggregate_quantity` (default), `drop` or `keep` |
| `analytics` | `top_k` (default ranking size), `min_cooccurrence_count` (minimum baskets for a pair) |
| `logging` | file and console levels, log rotation |

The file is validated at start-up; an invalid value stops the app with a clear
message. The dashboard's look is set in `.streamlit/config.toml`.

## Architecture

Layered: each layer only calls the layer below it. `src/app.py` creates every
component once and connects them; the dashboard only talks to that object.

```
ui            web dashboard: input, validation messages, display
 └── services / algorithms   analytics (pandas), co-occurrence graph, charts, exports
      └── db                 BasketRepository: the only code that writes SQL
           └── SQLite        members, items, baskets, basket_items (3NF)
core (config, logging, exceptions) and data (loading, cleaning) support all layers.
```

Object-oriented design: one class per responsibility, objects composed through
their constructors (dependency injection), an exception hierarchy
(`BasketAppError` → `ConfigError` / `DataValidationError` / `DatabaseError`),
and polymorphism through the Strategy pattern: `RankingStrategy` is an abstract
base class with `LiftRanking`, `ConfidenceRanking` and `CountRanking`
subclasses, so the graph ranks recommendations without knowing which rule it
was given. Each package's `__init__.py` lists the classes it offers to the
rest of the system.

## Project structure

```
├── config/config.yaml           settings
├── .streamlit/config.toml       dashboard theme
├── data/raw/                    original dataset (never modified)
├── data/processed/              cleaned CSV + SQLite database (generated)
├── src/
│   ├── main.py                  entry point: starts the dashboard
│   ├── app.py                   builds and connects all components
│   ├── core/                    config_manager, activity_logger, exceptions
│   ├── data/                    data_loader, data_cleaner
│   ├── db/                      database_manager, basket_repository, schema/*.sql
│   ├── algorithms/              cooccurrence_graph, ranking (strategies)
│   ├── services/                basket_analytics, visualisation_service, report_exporter
│   └── ui/                      dashboard (pages), web_components (charts, tables)
├── tests/                       one test file per module + fixtures
└── outputs/                     charts/, exports/, logs/ (generated)
```
