# Supermarket Basket Data Management and AI-Ready Analytics System

Coursework project for **WM9QF-15: Programming for Artificial Intelligence**.

A Python application that loads, validates and cleans supermarket basket data,
stores it in a normalised SQLite database, and lets you query, filter, edit,
analyse, chart and export it from an interactive terminal menu. An item
co-occurrence graph powers "customers who bought this also bought…"
recommendations ranked by support, confidence or lift.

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
python src/main.py                  # interactive menu (loads the dataset if the database is empty)
python src/main.py --reload         # reload the CSV from config.yaml, then open the menu
python src/main.py --data FILE.csv  # load another CSV with the same columns, then open the menu
python src/main.py --no-ui          # build database, 6 charts and the Excel report, then exit
```

### Menu

| # | Option | What it does |
|---|--------|--------------|
| 1 | Load / refresh data | Load any CSV with the configured columns → clean → store in SQLite; shows the cleaning report |
| 2 | Dataset overview | Records, units, members, items, baskets, date range, averages, graph size |
| 3 | View cleaned records | Page through every basket line |
| 4 | Search & filter | Member, item text, date range, year, month, min/max basket size (combined with AND); export the result to CSV |
| 5 | Manage baskets | View, add basket, add item, change quantity, change date, remove item, delete basket |
| 6 | Item & member insights | Most/least purchased items, most active members, purchases per member, common pairs, "also bought" |
| 7 | Trends & basket sizes | Monthly, day-of-week and busiest days; basket size distribution and statistics |
| 8 | Recommendations | Graph algorithms: top-k recommendations (heap), strongest pairs, centrality, BFS related items |
| 9 | Run SQL queries | Six example queries, or your own query (read-only: writes are blocked) |
| 10 | Create charts | Six PNG charts in `outputs/charts/`, opened in your viewer |
| 11 | Export reports | Full Excel report (one sheet per analysis), filtered CSV, all records CSV |

Type `b` at any prompt to go back to the main menu. Every action is logged to
`outputs/logs/activity.log`.

## Test

```bash
pytest                 # 211 tests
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

The file is validated at start-up; an invalid value stops the app with a clear message.

## Architecture

Layered: each layer only calls the layer below it. `src/app.py` creates every
component once and connects them; the UI only talks to that object.

```
ui            menu: input, validation messages, display
 └── services / algorithms   analytics (pandas), co-occurrence graph, charts, exports
      └── db                 BasketRepository: the only code that writes SQL
           └── SQLite        members, items, baskets, basket_items (3NF)
core (config, logging, exceptions) and data (loading, cleaning) support all layers.
```

## Project structure

```
├── config/config.yaml           settings
├── data/raw/                    original dataset (never modified)
├── data/processed/              cleaned CSV + SQLite database (generated)
├── src/
│   ├── main.py                  entry point and command-line options
│   ├── app.py                   builds and connects all components
│   ├── core/                    config_manager, activity_logger, exceptions
│   ├── data/                    data_loader, data_cleaner
│   ├── db/                      database_manager, basket_repository, schema/*.sql
│   ├── services/                basket_analytics, visualisation_service, report_exporter
│   ├── algorithms/              cooccurrence_graph (data structure + algorithms)
│   └── ui/                      user_interface (menu)
├── tests/                       one test file per module + fixtures
└── outputs/                     charts/, exports/, logs/ (generated)
```
