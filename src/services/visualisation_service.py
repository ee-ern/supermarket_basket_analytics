"""Charts: every figure is drawn from whatever data is passed in, saved as PNG."""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")                       # draw to files; works without a display
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph  # noqa: E402
from src.core.activity_logger import ActivityLogger  # noqa: E402
from src.core.exceptions import DataValidationError  # noqa: E402

logger = ActivityLogger.get_logger("VisualisationService")

# One consistent, colour-blind-safe style (single series -> one hue, no legend).
SERIES = "#257de0"          # main series colour
ACCENT = "#f47230"          # highlight (e.g. the mean line)
TEXT = "#191919"
MUTED = "#666666"
GRID = "#e6e6e6"
EDGE = "#9c9c9c"

plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 150, "savefig.bbox": "tight",
    "font.size": 10, "axes.titlesize": 13, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "axes.titlepad": 12,
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "text.color": TEXT,
    "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True,
})


class VisualisationService:
    """Creates the project's charts as PNG files in charts_dir.

    Each method takes a DataFrame produced by BasketAnalytics (or the graph),
    so the charts work for any dataset loaded into the database. Titles and
    subtitles are built from the data (counts, date range), never typed in.
    """

    def __init__(self, charts_dir: str | Path) -> None:
        self.charts_dir = Path(charts_dir)
        self.charts_dir.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _require(table: pd.DataFrame, columns: list[str], chart: str) -> None:
        if table.empty:
            raise DataValidationError(f"No data to draw the {chart} chart.")
        missing = set(columns) - set(table.columns)
        if missing:
            raise DataValidationError(f"{chart} chart needs columns {sorted(missing)}.")

    def _save(self, fig: plt.Figure, name: str, subtitle: str | None = None) -> Path:
        if subtitle:                            # one muted line between title and plot
            ax = fig.axes[0]
            ax.set_title(ax.get_title(loc="left"), loc="left", pad=26)
            ax.text(0.0, 1.02, subtitle, transform=ax.transAxes, color=MUTED, fontsize=9,
                    ha="left", va="bottom")
        path = self.charts_dir / f"{name}.png"
        fig.savefig(path, facecolor="white")
        plt.close(fig)
        logger.info("Saved chart %s", path)
        return path

    @staticmethod
    def _label_bars(ax: plt.Axes, bars, horizontal: bool) -> None:
        """Value at the end of each bar (selective direct labels)."""
        for bar in bars:
            value = bar.get_width() if horizontal else bar.get_height()
            if horizontal:
                ax.annotate(f"{value:,.0f}", (value, bar.get_y() + bar.get_height() / 2),
                            xytext=(4, 0), textcoords="offset points", va="center",
                            fontsize=8, color=MUTED)
            else:
                ax.annotate(f"{value:,.0f}", (bar.get_x() + bar.get_width() / 2, value),
                            xytext=(0, 3), textcoords="offset points", ha="center",
                            fontsize=8, color=MUTED)

    # ================================================================= charts
    def top_items_chart(self, top_items: pd.DataFrame, total_baskets: int) -> Path:
        """Horizontal bars: items in the most baskets (biggest at the top)."""
        self._require(top_items, ["item_name", "baskets"], "top items")
        data = top_items.iloc[::-1]
        fig, ax = plt.subplots(figsize=(8, max(3.0, 0.38 * len(data) + 1)))
        bars = ax.barh(data["item_name"], data["baskets"], color=SERIES, height=0.65)
        self._label_bars(ax, bars, horizontal=True)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Baskets containing the item")
        ax.set_title(f"Top {len(data)} items by number of baskets")
        ax.margins(x=0.12)
        return self._save(fig, "top_items",
                          f"Out of {total_baskets:,} baskets. Ranked by baskets, not units.")

    def monthly_trend_chart(self, monthly: pd.DataFrame) -> Path:
        """Line: baskets per month, with the monthly average for reference."""
        self._require(monthly, ["month", "baskets"], "monthly trend")
        months = pd.Series(pd.PeriodIndex(monthly["month"], freq="M").to_timestamp())
        fig, ax = plt.subplots(figsize=(9, 4))
        ax.plot(months, monthly["baskets"], color=SERIES, linewidth=2, marker="o",
                markersize=4)
        mean = monthly["baskets"].mean()
        ax.axhline(mean, color=ACCENT, linewidth=1.2, linestyle="--")
        ax.annotate(f"average {mean:,.0f}", (months.iloc[-1], mean), xytext=(4, 4),
                    textcoords="offset points", color=ACCENT, fontsize=8)
        peak = monthly["baskets"].idxmax()
        ax.annotate(f"peak {monthly.loc[peak, 'baskets']:,} ({monthly.loc[peak, 'month']})",
                    (months.iloc[peak], monthly.loc[peak, "baskets"]), xytext=(0, 8),
                    textcoords="offset points", ha="center", fontsize=8, color=MUTED)
        ax.set_ylim(bottom=0, top=monthly["baskets"].max() * 1.15)
        ax.set_ylabel("Baskets")
        ax.set_title("Baskets per month")
        fig.autofmt_xdate()
        return self._save(fig, "monthly_trend",
                          f"{monthly['month'].iloc[0]} to {monthly['month'].iloc[-1]}, "
                          f"{monthly['baskets'].sum():,} baskets in total.")

    def basket_size_chart(self, distribution: pd.DataFrame) -> Path:
        """Bars: how many baskets have 1, 2, 3 ... distinct items."""
        self._require(distribution, ["basket_size", "baskets"], "basket size")
        fig, ax = plt.subplots(figsize=(8, 4))
        bars = ax.bar(distribution["basket_size"].astype(str), distribution["baskets"],
                      color=SERIES, width=0.7)
        self._label_bars(ax, bars, horizontal=False)
        ax.grid(axis="x", visible=False)
        ax.set_xlabel("Distinct items in the basket")
        ax.set_ylabel("Baskets")
        ax.set_title("Basket size distribution")
        ax.margins(y=0.12)
        total = distribution["baskets"].sum()
        mean = (distribution["basket_size"] * distribution["baskets"]).sum() / total
        return self._save(fig, "basket_sizes",
                          f"{total:,} baskets; average {mean:.2f} distinct items per basket.")

    def active_members_chart(self, members: pd.DataFrame) -> Path:
        """Horizontal bars: members with the most baskets."""
        self._require(members, ["member_id", "baskets"], "active members")
        data = members.iloc[::-1]
        fig, ax = plt.subplots(figsize=(8, max(3.0, 0.38 * len(data) + 1)))
        bars = ax.barh(data["member_id"].astype(str), data["baskets"], color=SERIES,
                       height=0.65)
        self._label_bars(ax, bars, horizontal=True)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel("Baskets (shopping trips)")
        ax.set_ylabel("Member number")
        ax.set_title(f"Top {len(data)} most active members")
        ax.margins(x=0.12)
        return self._save(fig, "active_members")

    def weekday_chart(self, weekdays: pd.DataFrame) -> Path:
        """Bars: baskets per day of the week."""
        self._require(weekdays, ["weekday", "baskets"], "weekday")
        fig, ax = plt.subplots(figsize=(8, 4))
        bars = ax.bar([day[:3] for day in weekdays["weekday"]], weekdays["baskets"],
                      color=SERIES, width=0.7)
        self._label_bars(ax, bars, horizontal=False)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Baskets")
        ax.set_title("Baskets by day of the week")
        ax.margins(y=0.12)
        spread = weekdays["baskets"].max() - weekdays["baskets"].min()
        return self._save(fig, "weekday_activity",
                          f"Busiest minus quietest day: {spread:,} baskets.")

    def network_chart(self, graph: ItemCooccurrenceGraph, top_items: int = 20,
                      max_edges: int = 40) -> Path:
        """Co-occurrence network of the most frequent items.

        Node size = baskets containing the item; edge width = baskets shared.
        Only the strongest max_edges links are drawn so the picture stays readable.
        """
        import networkx as nx

        if graph.node_count == 0:
            raise DataValidationError("No data to draw the network chart.")
        g = graph.to_networkx(top_items=top_items)
        strongest = sorted(g.edges(data="weight"), key=lambda e: e[2], reverse=True)[:max_edges]
        g = nx.Graph()
        for a, b, w in strongest:
            g.add_edge(a, b, weight=w)
        if g.number_of_edges() == 0:
            raise DataValidationError("No item pairs to draw.")
        positions = nx.spring_layout(g, seed=42, k=1.6 / math.sqrt(g.number_of_nodes()),
                                     weight="weight")
        sizes = [graph.baskets_with(node) for node in g.nodes]
        weights = [w for _, _, w in g.edges(data="weight")]
        fig, ax = plt.subplots(figsize=(10, 8))
        ax.axis("off")
        nx.draw_networkx_edges(g, positions, ax=ax, edge_color=EDGE, alpha=0.6,
                               width=[0.5 + 5 * w / max(weights) for w in weights])
        nx.draw_networkx_nodes(g, positions, ax=ax, node_color=SERIES, edgecolors="white",
                               linewidths=1.5,
                               node_size=[150 + 1800 * s / max(sizes) for s in sizes])
        # Label below each circle; bigger circles push their label further down.
        biggest = max(sizes)
        label_positions = {node: (x, y - 0.05 - 0.07 * graph.baskets_with(node) / biggest)
                           for node, (x, y) in positions.items()}
        nx.draw_networkx_labels(g, label_positions, ax=ax, font_size=8, font_color=TEXT)
        ax.set_title(f"Items bought together: strongest {g.number_of_edges()} links among "
                     f"the top {top_items} items")
        return self._save(fig, "cooccurrence_network",
                          "Circle size = baskets with the item. Line width = baskets "
                          "containing both items.")

    # ================================================================== all
    def create_all(self, analytics, graph: ItemCooccurrenceGraph,
                   n: int = 10) -> list[Path]:
        """Draw every chart from the current database; return the file paths."""
        overview = analytics.overview()
        if overview["baskets"] == 0:
            raise DataValidationError("The database is empty: load data first.")
        paths = [
            self.top_items_chart(analytics.top_items(n), overview["baskets"]),
            self.monthly_trend_chart(analytics.monthly_activity()),
            self.basket_size_chart(analytics.basket_size_distribution()),
            self.active_members_chart(analytics.most_active_members(n)),
            self.weekday_chart(analytics.weekday_activity()),
            self.network_chart(graph, top_items=max(n * 2, 10)),
        ]
        logger.info("Created %s charts at %s", len(paths), datetime.now().isoformat("T", "seconds"))
        return paths
