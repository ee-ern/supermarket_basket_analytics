# Export every analysis to a multi-sheet Excel report.

from __future__ import annotations

import io
import re
from typing import TYPE_CHECKING, Any

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph
    from src.services.basket_analytics import BasketAnalytics

logger = ActivityLogger.get_logger("ReportExporter")
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


class ReportExporter:
    @staticmethod
    def to_excel(sheets: dict[str, pd.DataFrame]) -> bytes:
        # one sheet per table, empty tables skipped
        sheets = {title: table for title, table in sheets.items() if not table.empty}
        if not sheets:
            raise DataValidationError("Nothing to export: every table is empty.")
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            for title, table in sheets.items():
                sheet = _UNSAFE.sub(" ", title)[:31] or "Sheet"   # Excel's limit is 31
                table.to_excel(writer, sheet_name=sheet, index=False)
                worksheet = writer.sheets[sheet]
                for i, column in enumerate(table.columns, start=1):
                    width = max([len(str(column))] + [len(str(v)) for v in table[column].head(200)])
                    worksheet.column_dimensions[worksheet.cell(1, i).column_letter].width = \
                        min(width + 2, 60)
                worksheet.freeze_panes = "A2"
        logger.info("Built Excel report with %s sheets", len(sheets))
        return buffer.getvalue()

    @staticmethod
    def _key_values(values: dict[str, Any]) -> pd.DataFrame:
        return pd.DataFrame({"measure": [k.replace("_", " ") for k in values],
                             "value": [str(v) for v in values.values()]})

    def full_report_sheets(self, analytics: BasketAnalytics, graph: ItemCooccurrenceGraph,
                           n: int, min_pair_count: int = 1,
                           cleaning: dict[str, pd.DataFrame] | None = None,
                           ) -> dict[str, pd.DataFrame]:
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
        return {**(cleaning or {}), **sheets}
