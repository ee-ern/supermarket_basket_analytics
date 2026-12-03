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

Running it loads and cleans the dataset, prints a cleaning report, and
saves the cleaned data to `data/processed/` and the item-name mapping to
`outputs/exports/`. Both folders are created automatically.

## Test

```bash
pytest                 # run all tests
pytest --cov           # with coverage report
```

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
├── data/processed/            cleaned CSV + SQLite database (generated)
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
└── outputs/                   charts/, exports/, logs/ (generated)
```
