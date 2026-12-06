"""Export results to CSV and to a multi-sheet Excel report."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph
    from src.data.data_cleaner import CleaningReport
    from src.services.basket_analytics import BasketAnalytics

logger = ActivityLogger.get_logger("ReportExporter")
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


class ReportExporter:
    """Writes DataFrames to timestamped files in exports_dir.

    Timestamps in file names mean an export never overwrites an earlier one.
    """

    def __init__(self, exports_dir: str | Path) -> None:
        self.exports_dir = Path(exports_dir)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str, suffix: str) -> Path:
        safe = _UNSAFE.sub("_", name).strip("_") or "export"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.exports_dir / f"{safe}_{stamp}{suffix}"
        counter = 2
        while path.exists():                      # two exports in the same second
            path = self.exports_dir / f"{safe}_{stamp}_{counter}{suffix}"
            counter += 1
        return path

    # ------------------------------------------------------------------ CSV
    def export_csv(self, table: pd.DataFrame, name: str) -> Path:
        """Save one table (e.g. filtered basket lines) as CSV."""
        if table.empty:
            raise DataValidationError("Nothing to export: the table is empty.")
        path = self._path(name, ".csv")
        table.to_csv(path, index=False, date_format="%Y-%m-%d")
        logger.info("Exported %s rows to %s", len(table), path)
        return path

    # ---------------------------------------------------------------- Excel
    def export_excel(self, sheets: dict[str, pd.DataFrame], name: str) -> Path:
        """Save several tables as sheets of one .xlsx file, with readable column widths."""
        sheets = {title: table for title, table in sheets.items() if not table.empty}
        if not sheets:
            raise DataValidationError("Nothing to export: every table is empty.")
        path = self._path(name, ".xlsx")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for title, table in sheets.items():
                sheet = _UNSAFE.sub(" ", title)[:31] or "Sheet"   # Excel's limit is 31
                table.to_excel(writer, sheet_name=sheet, index=False)
                worksheet = writer.sheets[sheet]
                for i, column in enumerate(table.columns, start=1):
                    width = max([len(str(column))] + [len(str(v)) for v in table[column].head(200)])
                    worksheet.column_dimensions[worksheet.cell(1, i).column_letter].width = \
                        min(width + 2, 60)
                worksheet.freeze_panes = "A2"
        logger.info("Exported Excel report with %s sheets to %s", len(sheets), path)
        return path

    # ----------------------------------------------------------- full report
    @staticmethod
    def _key_values(values: dict[str, Any]) -> pd.DataFrame:
        return pd.DataFrame({"measure": [k.replace("_", " ") for k in values],
                             "value": [str(v) for v in values.values()]})

    def full_report_sheets(self, analytics: BasketAnalytics, graph: ItemCooccurrenceGraph,
                           n: int, min_pair_count: int = 1,
                           cleaning: CleaningReport | None = None) -> dict[str, pd.DataFrame]:
        """Every analysis in the system, one table per sheet, from the current database."""
        sheets: dict[str, pd.DataFrame] = {
            "Overview": self._key_values({**analytics.overview(), **graph.summary()}),
            "Top items": analytics.top_items(n),
            "Bottom items": analytics.bottom_items(n),
            "Active members": analytics.most_active_members(n),
            "Member spread": self._key_values(analytics.member_purchase_summary()),
            "Monthly": analytics.monthly_activity(),
            "Weekday": analytics.weekday_activity(),
            "Basket sizes": analytics.basket_size_distribution(),
            "Common pairs": analytics.common_pairs(n, min_count=min_pair_count),
            "Pairs by lift": graph.to_frame(graph.strongest_pairs(n, "lift", min_pair_count)),
            "Central items": pd.DataFrame(graph.centrality(n)),
        }
        if cleaning is not None:
            sheets = {"Cleaning": pd.DataFrame(cleaning.summary_rows(), columns=["step", "value"]),
                      **sheets}
        return sheets

    def export_full_report(self, analytics: BasketAnalytics, graph: ItemCooccurrenceGraph,
                           n: int, min_pair_count: int = 1,
                           cleaning: CleaningReport | None = None) -> Path:
        return self.export_excel(
            self.full_report_sheets(analytics, graph, n, min_pair_count, cleaning),
            "basket_analytics_report")
