# Supermarket Basket Data Management and AI-Ready Analytics System

Coursework project for **WM9QF-15: Programming for Artificial Intelligence**.

## Setup in VS Code (macOS)

1. Extract `supermarket_basket_analytics` and open the folder in **Visual Studio Code**.
2. Open **Terminal -> New Terminal** and run the steps in order:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python src/main.py
```

3. Ensure `.venv` is selected as your Python interpreter (`Cmd+Shift+P` -> `Python: Select Interpreter`).

## Planned Structure

- `.vscode/`: Workspace settings, debugger launch configs, and recommended extensions.
- `config/config.yaml`: Paths, cleaning settings, and analytics parameters.
- `data/raw/`: Source dataset (`Supermarket_dataset_PAI.csv`).
- `data/processed/`: Cleaned CSV and SQLite database files.
- `src/`: Modular OOP source files (`main.py`, `data_loader.py`, `data_cleaner.py`, `database_manager.py`, `basket_repository.py`, `basket_analytics.py`, `algorithm_service.py`, `visualisation_service.py`, `report_exporter.py`, `activity_logger.py`, `user_interface.py`).
- `tests/`: Automated `pytest` unit and integration tests.
- `outputs/`: Charts (`charts/`), exported files (`exports/`), and logs (`logs/`).
