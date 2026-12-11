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
`Ctrl+C` in the terminal.

Loading the CSV is a backend step. On the first start the database is empty,
so `main.py` cleans the CSV set in `config.yaml` and loads it into SQLite,
printing the cleaning report. To clean and load it again (this replaces any
edits made in the dashboard):

```bash
python src/main.py --reload
```

To check the data with SQL, run the six example queries (GROUP BY, JOINs, a
sub-query in HAVING, nested aggregation). The results are printed and saved to
`outputs/logs/example_queries.txt`; the dashboard does not start:

```bash
python src/main.py --queries
```

### Dashboard pages

| Page | What it does |
|------|--------------|
| Dashboard | Filters in the sidebar (date range, year, month, member, item, basket size) drive everything on the page. Tabs: **Overview** (headline numbers, key findings, monthly trend, top items, basket-size donut, data-quality report), **Trends** (daily line with 7-day average, weekday × month heatmap, weekday bars, year-on-year bars), **Products** (top and bottom items, sales concentration curve, bought-together heatmap, common pairs), **Customers** (visit histogram, visits-vs-variety bubbles, top members, member table). **Export**: Excel report of every analysis and the basket lines as CSV, both following the filters; every chart has its own *Download as PNG* and *Show data* buttons (hover over it) |
| Recommendations | Co-occurrence graph: top-k recommendations (heap) by lift / confidence / count, strongest pairs, most connected items, related items (BFS) and an item network |
| Manage baskets | Search baskets by member, item and date; open one to change quantities, remove or add items, get "often bought with this basket" suggestions, create a new basket or delete one (with confirmation) |

Every page visit, change and download is logged to `outputs/logs/activity.log`.

## How changes are saved

Every add, update and delete is written to the SQLite file
`data/processed/supermarket_baskets.db` inside a transaction, so it is kept
after the program closes. The analytics and the co-occurrence graph reload
automatically after a change, so every chart, recommendation and export
includes your edits.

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
| `paths` | dataset, cleaned CSV, database, schema folder, log file |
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
 └── services / algorithms   analytics (pandas), co-occurrence graph, Excel export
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
│   ├── main.py                  entry point: loads the data if needed, starts the dashboard
│   ├── app.py                   builds and connects all components
│   ├── core/                    config_manager, activity_logger, exceptions
│   ├── data/                    data_loader, data_cleaner
│   ├── db/                      database_manager, basket_repository, schema/*.sql
│   ├── algorithms/              cooccurrence_graph, ranking (strategies)
│   ├── services/                basket_analytics, report_exporter
│   └── ui/                      dashboard (pages), charts (Altair), web_components
├── tests/                       one test file per module + fixtures
└── outputs/logs/               activity log (generated)
```
