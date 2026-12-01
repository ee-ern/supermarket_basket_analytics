# Supermarket Basket Data Management and AI-Ready Analytics System

Coursework project for **WM9QF-15: Programming for Artificial Intelligence**.

A Python application that loads, cleans, stores (SQLite), queries, analyses
and visualises supermarket basket data, with an item co-occurrence graph for
"customers who bought this also bought…" insights.

## Setup (macOS, VS Code)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Select `.venv` as the interpreter in VS Code (`Cmd+Shift+P` → `Python: Select Interpreter`).

The dataset must be at `data/raw/Supermarket_dataset_PAI.csv`.

## Run

```bash
python src/main.py
```

## Test and lint

```bash
pytest                 # run all tests
pytest --cov           # with coverage report
ruff check .           # lint
```

Tests also run automatically on GitHub for every push (`.github/workflows/ci.yml`).

## Configuration

All settings live in `config/config.yaml`: file paths, the expected CSV
columns, the date format, the duplicate-handling policy
(`aggregate_quantity`, `drop` or `keep`), analytics defaults and logging
levels. The file is validated at start-up; an invalid value stops the app
with a clear message.

## Architecture

Layered: each layer only calls the layer below it.

```
ui  (CLI menu: input and output only)
 └── services / algorithms  (analytics, graph, charts, exports)
      └── db  (repository: the only code that writes SQL)
           └── SQLite database
core (config, logging, exceptions) and data (loading, cleaning) support all layers.
```

## Project structure

```
├── config/config.yaml         settings
├── data/raw/                  original dataset (never modified)
├── data/processed/            cleaned CSV + SQLite database
├── src/
│   ├── main.py                entry point: builds objects, starts the CLI
│   ├── core/                  config_manager, activity_logger, exceptions
│   ├── data/                  data_loader, data_cleaner
│   ├── db/                    database_manager, basket_repository, schema/*.sql
│   ├── services/              basket_analytics, visualisation, report_exporter
│   ├── algorithms/            co-occurrence graph data structure + algorithms
│   └── ui/                    command-line menu
├── tests/
│   ├── conftest.py            shared fixtures (sample CSV, temp config, in-memory DB)
│   ├── fixtures/              small hand-checked sample data
│   └── test_*.py
├── outputs/                   charts/, exports/, logs/
└── docs/                      decisions.md, ai_use_log.md, sql_examples.md, diagrams/
```

## Documentation

- `docs/decisions.md` — design decisions, alternatives and reasons
- `docs/ai_use_log.md` — record of AI assistance and how it was checked
- `docs/sql_examples.md` — example SQL queries with outputs
- `docs/diagrams/` — class and ER diagrams
