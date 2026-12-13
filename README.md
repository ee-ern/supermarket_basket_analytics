# Supermarket Basket Analytics

Coursework for **WM9QF-15 Programming for Artificial Intelligence**.

This app takes a supermarket's raw purchase records and turns them into something staff can actually use. It cleans the data and stores it in a SQLite database. You then explore it through a web dashboard: filter it, view charts, edit baskets, export reports, and see which items customers tend to buy together.

---

## What you need

- **Python 3.11 or newer**
- **SQLite 3.37 or newer.** It comes with Python. To check your version:
  ```bash
  python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
  ```

The steps below are written for macOS. They also work on Linux, and on Windows with small changes, such as activating the environment with `.venv\Scripts\activate`.

---

## Getting started

**1. Get the code**

```bash
git clone https://github.com/ee-ern/supermarket_basket_analytics.git
cd supermarket_basket_analytics
```

**2. Create a virtual environment and install the packages**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If you use VS Code, press `Cmd+Shift+P`, choose **Python: Select Interpreter**, and pick `.venv`.

**3. Start the app**

```bash
python src/main.py
```

Your browser opens the dashboard at http://localhost:8501. To stop the app, press `Ctrl+C` in the terminal.

The first time you run it, the database is empty. The app cleans the CSV in `data/raw/`, loads it into SQLite and prints a short cleaning report before the dashboard opens. After that it starts straight away.

---

## Using the dashboard

The dashboard has three pages, listed in the sidebar.

**Dashboard.** This is the main view. Use the filters in the sidebar to narrow the data by member, item, date range, year, month or basket size. Every number, chart and export on the page follows the filters. The tabs cover:
- **Overview:** headline figures and key findings
- **Trends:** activity over time
- **Products:** popular, rare and paired items
- **Customers:** member activity

The **Export** button downloads an Excel report or the filtered data as CSV.

**Recommendations.** Pick an item to see what customers usually buy with it, ranked by lift, confidence or count. Other tabs show:
- the strongest item pairs
- the most connected items
- related items within one or two steps
- a network picture of how items link up

**Manage baskets.** Search for baskets by member, item or date. You can open a basket to change quantities, add or remove items, or delete it. You can also create a new basket. The app asks you to confirm before it deletes a basket.

Hover over any chart to find **Download as PNG** and **Show data**.

---

## Your edits are saved

Every change you make in the dashboard is saved straight to the database file, `data/processed/supermarket_baskets.db`. Your edits are still there next time you start the app, and all charts and recommendations update to include them.

To start again from the original CSV, run:

```bash
python src/main.py --reload
```

> ⚠️ This replaces the database, so any edits made in the dashboard are lost.

---

## Running SQL yourself

Loading and SQL queries are kept out of the dashboard, so staff can't damage the data by accident. To query the database directly, use the `sqlite3` tool in a terminal:

```bash
sqlite3 -cmd ".headers on" -cmd ".mode box" data/processed/supermarket_baskets.db
```

Then type a query, for example the five most bought items:

```sql
SELECT i.item_name, COUNT(*) AS baskets
FROM basket_items bi JOIN items i ON i.item_id = bi.item_id
GROUP BY i.item_id ORDER BY baskets DESC LIMIT 5;
```

Type `.quit` to leave. If you change data this way, restart the dashboard afterwards so it picks up the changes.

---

## Running the tests

```bash
pytest           # runs all tests, including the dashboard (no browser needed)
pytest --cov     # also shows how much of the code the tests cover
```

---

## Changing settings

Settings live in `config/config.yaml`, so you can change them without touching the code:

| Setting | What it controls |
|---------|------------------|
| `paths` | Where the dataset, database and log file are |
| `dataset.columns` | Which CSV columns hold the member, date and item |
| `cleaning` | The date format, and what to do with repeated rows: combine them into a quantity (default), drop them or keep them |
| `analytics` | How many results rankings show, and the minimum number of shared baskets for a pair to count |
| `logging` | How much detail goes into the log |

If a setting is invalid, the app stops at start-up and tells you what's wrong. The dashboard's colours and fonts are set in `.streamlit/config.toml`.

Every page visit, edit and download is recorded in `outputs/logs/activity.log`.

---

## How the code is organised

The code is split into layers, and each layer only talks to the one below it:

```
ui          the dashboard: what users see and click
services    analytics and Excel export
algorithms  the co-occurrence graph and ranking rules
db          the only place that runs SQL
data        loading and cleaning the CSV
core        settings, logging and error types
```

`src/app.py` builds all the pieces once and connects them. `src/main.py` is the entry point you run.

```
├── config/config.yaml        settings
├── .streamlit/config.toml    dashboard theme
├── data/raw/                 original dataset (never changed)
├── data/processed/           cleaned CSV and database (created by the app)
├── src/
│   ├── main.py               start here
│   ├── app.py                connects everything
│   ├── core/                 config, logging, exceptions
│   ├── data/                 data_loader, data_cleaner
│   ├── db/                   database_manager, basket_repository, schema/*.sql
│   ├── algorithms/           cooccurrence_graph, ranking
│   ├── services/             basket_analytics, report_exporter
│   └── ui/                   dashboard, charts
├── tests/                    one test file per module, plus sample data
└── outputs/logs/             activity log (created by the app)
```

---

## Something not working?

- **`ModuleNotFoundError`:** the virtual environment probably isn't active. Run `source .venv/bin/activate` and try again.
- **The dashboard shows old data after editing the database in sqlite3:** restart the app with `Ctrl+C`, then `python src/main.py`.
- **You want a clean start:** run `python src/main.py --reload`.
