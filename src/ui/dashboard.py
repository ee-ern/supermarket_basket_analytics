"""Web dashboard (Streamlit): the same system as the terminal menu, in the browser.

Run with:   streamlit run src/ui/dashboard.py      (or: python src/main.py --web)

Like the terminal UI, every page only collects input, calls a BasketApp
component and shows the result - no SQL or analysis lives here. Pages are
methods of Dashboard, chosen from a {name: method} table in the sidebar.
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import streamlit as st

# `streamlit run` executes this file directly, so make the project importable.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.algorithms.ranking import RANKINGS  # noqa: E402
from src.app import BasketApp  # noqa: E402
from src.core.config_manager import DEFAULT_CONFIG_PATH, ConfigManager  # noqa: E402
from src.core.exceptions import BasketAppError  # noqa: E402
from src.db.basket_repository import EXAMPLE_QUERIES  # noqa: E402
from src.services.basket_analytics import BasketFilter  # noqa: E402
from src.ui import web_components as ui  # noqa: E402

CONFIG_ENV = "BASKET_CONFIG"      # optional: path to another config.yaml (used by tests)


@st.cache_resource
def get_app(config_path: str) -> BasketApp:
    """One BasketApp for the whole session (Streamlit re-runs this file on every click)."""
    app = BasketApp(ConfigManager(config_path))
    if not app.has_data():
        app.load_dataset()
    return app


class Dashboard:
    """One method per page; the sidebar picks which one runs."""

    def __init__(self, app: BasketApp) -> None:
        self.app = app
        self.pages: dict[str, Callable[[], None]] = {
            "Overview": self.overview,
            "Filter & analyse": self.filter_page,
            "Search records (SQL)": self.search_page,
            "Manage baskets": self.manage_page,
            "Items & members": self.insights_page,
            "Trends": self.trends_page,
            "Recommendations": self.recommendations_page,
            "SQL queries": self.sql_page,
            "Charts & exports": self.exports_page,
            "Load data": self.load_page,
        }

    # ================================================================ layout
    def render(self) -> None:
        st.set_page_config(page_title="Supermarket Basket Analytics", layout="wide")
        st.sidebar.title("Basket Analytics")
        counts = self.app.repository.summary_counts()
        st.sidebar.caption(f"{counts['baskets']:,} baskets · {counts['members']:,} members · "
                           f"{counts['items']:,} items")
        page = st.sidebar.radio("Go to", list(self.pages), key="page")
        st.title(page)
        try:
            if page != "Load data" and not self.app.has_data():
                raise BasketAppError("The database is empty. Open 'Load data' first.")
            self.pages[page]()
        except BasketAppError as exc:          # expected problems: show, never crash
            st.error(str(exc))
            self.app.logger.warning(f"Dashboard error: {exc}")

    def _done(self, action: str, message: str, **details: object) -> None:
        """Confirm and log a change made by the user."""
        st.success(message)
        self.app.logger.log_action(action, source="dashboard", **details)

    def _item_choice(self, label: str, key: str) -> str:
        """Pick an item from those in the data (no typing errors possible)."""
        items = self.app.graph.items()
        default = self.app.analytics.top_items(1)["item_name"].iloc[0]
        return st.selectbox(label, items, index=items.index(default), key=key)

    # ============================================================== overview
    def overview(self) -> None:
        a = self.app.analytics
        overview = a.overview()
        ui.metrics({"baskets": overview["baskets"], "members": overview["members"],
                    "items": overview["items"], "basket_lines": overview["basket_lines"]})
        ui.metrics({"units_bought": overview["total_quantity"],
                    "avg_items_per_basket": overview["avg_items_per_basket"],
                    "avg_baskets_per_member": overview["avg_baskets_per_member"],
                    "months_covered": len(a.available_range()["months"])})
        st.caption(f"Data from {overview['first_date']} to {overview['last_date']}.")
        left, right = st.columns(2)
        with left:
            ui.line_chart(a.monthly_activity(), "month", "baskets", "Baskets per month")
        with right:
            ui.bar_chart(a.top_items(), "item_name", "baskets", "Most purchased items")
        if self.app.last_cleaning is not None:
            with st.expander("Cleaning report (last load)"):
                ui.table(pd.DataFrame(self.app.last_cleaning.summary_rows(),
                                      columns=["step", "value"]))

    # ================================================================ filter
    def filter_page(self) -> None:
        coverage = self.app.analytics.available_range()
        st.caption("Set any criteria; they combine with AND. Leave a field empty to ignore it.")
        with st.form("filter"):
            c1, c2, c3 = st.columns(3)
            member = c1.number_input("Member number", min_value=0, step=1, value=0,
                                     help="0 = any member")
            item = c2.text_input("Item name contains")
            dates = c3.date_input("Date range", value=(), min_value=coverage["first_date"],
                                  max_value=coverage["last_date"])
            c4, c5, c6 = st.columns(3)
            year = c4.selectbox("Year", ["Any", *coverage["years"]])
            month = c5.selectbox("Month", ["Any", *range(1, 13)])
            sizes = c6.slider("Basket size (items)", 1, self._largest_basket(),
                              (1, self._largest_basket()))
            submitted = st.form_submit_button("Apply filters", type="primary")
        if not submitted:
            return
        criteria = BasketFilter(
            member_id=int(member) or None, item=item or None,
            date_from=dates[0] if len(dates) >= 1 else None,
            date_to=dates[1] if len(dates) == 2 else None,
            year=None if year == "Any" else int(year),
            month=None if month == "Any" else int(month),
            min_size=sizes[0] if sizes[0] > 1 else None,
            max_size=sizes[1] if sizes[1] < self._largest_basket() else None)
        result = self.app.analytics.filter(criteria)
        self.app.logger.log_action("filter", source="dashboard", criteria=criteria.describe())
        st.subheader(f"Matches for: {criteria.describe()}")
        ui.metrics(self.app.analytics.filter_summary(criteria), columns=5)
        ui.table(result, height=400)
        ui.csv_download(result, "filtered_basket_lines.csv", "Download these rows (CSV)")

    def _largest_basket(self) -> int:
        return int(self.app.analytics.basket_size_stats()["max"])

    # ================================================================ search
    def search_page(self) -> None:
        st.caption("Runs a parameterised SQL query in the repository (BasketRepository.search).")
        with st.form("search"):
            c1, c2, c3, c4 = st.columns(4)
            member = c1.number_input("Member number", min_value=0, step=1, value=0,
                                     help="0 = any member")
            item = c2.text_input("Item name contains")
            date_from = c3.date_input("From", value=None)
            date_to = c4.date_input("To", value=None)
            limit = st.slider("Maximum rows", 10, 5000, 500, step=10)
            submitted = st.form_submit_button("Search", type="primary")
        if submitted:
            rows = self.app.repository.search(member_id=int(member) or None, item=item or None,
                                              date_from=date_from, date_to=date_to, limit=limit)
            self.app.logger.log_action("search_records", source="dashboard", rows=len(rows))
            st.write(f"{len(rows):,} rows (limit {limit:,})")
            ui.table([dict(row) for row in rows], height=450)

    # ================================================================== CRUD
    def manage_page(self) -> None:
        repo = self.app.repository
        view, add, edit, delete = st.tabs(["View", "Add", "Update", "Delete"])
        with view:
            self._view_basket(repo)
        with add:
            self._add_forms(repo)
        with edit:
            self._update_forms(repo)
        with delete:
            self._delete_forms(repo)

    def _view_basket(self, repo) -> None:
        c1, c2 = st.columns(2)
        basket_id = c1.number_input("Basket id", min_value=1, step=1, key="view_basket")
        basket = repo.get_basket(int(basket_id))
        if basket is None:
            c1.warning(f"Basket {basket_id} does not exist.")
        else:
            c1.write(f"**Member {basket['member_id']}** · {basket['purchase_date']}")
            with c1:
                ui.table(basket["items"])
        member = c2.number_input("Member number", min_value=1, step=1, key="view_member")
        with c2:
            ui.table([dict(row) for row in repo.get_member_baskets(int(member))])

    def _add_forms(self, repo) -> None:
        with st.form("add_basket"):
            st.markdown("**New basket**")
            member = st.number_input("Member number", min_value=1, step=1)
            day = st.date_input("Purchase date")
            if st.form_submit_button("Create basket"):
                basket_id = repo.add_basket(int(member), day)
                self._done("add_basket", f"Created basket {basket_id}.", basket_id=basket_id)
        with st.form("add_item"):
            st.markdown("**Add an item to a basket**")
            basket_id = st.number_input("Basket id", min_value=1, step=1)
            item = st.text_input("Item name (new items are created)")
            quantity = st.number_input("Quantity", min_value=1, step=1, value=1)
            if st.form_submit_button("Add item"):
                total = repo.add_item(int(basket_id), item, int(quantity))
                self._done("add_item", f"Basket {basket_id}: '{item}' quantity is now {total}.",
                           basket_id=basket_id, item=item)

    def _update_forms(self, repo) -> None:
        with st.form("update_quantity"):
            st.markdown("**Change an item's quantity**")
            basket_id = st.number_input("Basket id", min_value=1, step=1)
            item = st.text_input("Item name")
            quantity = st.number_input("New quantity", min_value=1, step=1, value=1)
            if st.form_submit_button("Update quantity"):
                repo.update_quantity(int(basket_id), item, int(quantity))
                self._done("update_quantity", "Quantity updated.", basket_id=basket_id)
        with st.form("update_date"):
            st.markdown("**Change a basket's date**")
            basket_id = st.number_input("Basket id", min_value=1, step=1, key="date_basket")
            day = st.date_input("New date")
            if st.form_submit_button("Update date"):
                repo.update_basket_date(int(basket_id), day)
                self._done("update_basket_date", "Date updated.", basket_id=basket_id)

    def _delete_forms(self, repo) -> None:
        with st.form("remove_item"):
            st.markdown("**Remove an item from a basket**")
            basket_id = st.number_input("Basket id", min_value=1, step=1)
            item = st.text_input("Item name")
            if st.form_submit_button("Remove item"):
                repo.remove_item(int(basket_id), item)
                self._done("remove_item", f"Removed '{item}'.", basket_id=basket_id)
        with st.form("delete_basket"):
            st.markdown("**Delete a whole basket** (its items are deleted too)")
            basket_id = st.number_input("Basket id", min_value=1, step=1, key="delete_basket_id")
            sure = st.checkbox("Yes, delete this basket")
            if st.form_submit_button("Delete basket", type="primary"):
                if not sure:
                    raise BasketAppError("Tick the box to confirm the delete.")
                repo.delete_basket(int(basket_id))
                self._done("delete_basket", f"Deleted basket {basket_id}.", basket_id=basket_id)

    # ============================================================== insights
    def insights_page(self) -> None:
        a = self.app.analytics
        n = st.slider("How many results", 5, 50, self.app.top_k)
        items_tab, members_tab, pairs_tab, also_tab = st.tabs(
            ["Items", "Members", "Item pairs", "Also bought"])
        with items_tab:
            left, right = st.columns(2)
            with left:
                ui.bar_chart(a.top_items(n), "item_name", "baskets", f"Top {n} items")
            with right:
                ui.bar_chart(a.bottom_items(n), "item_name", "baskets", f"Bottom {n} items",
                             order="ascending")
        with members_tab:
            ui.metrics(a.member_purchase_summary(), columns=5)
            members = a.most_active_members(n).assign(member=lambda d: d["member_id"].astype(str))
            ui.bar_chart(members, "member", "baskets", f"Top {n} most active members")
        with pairs_tab:
            pairs = a.common_pairs(n)
            ui.bar_chart(pairs.assign(pair=pairs["item_a"] + " + " + pairs["item_b"]),
                         "pair", "baskets", f"Top {n} item pairs (SQL self-join)")
        with also_tab:
            item = self._item_choice("Customers who bought...", "also_item")
            ui.table(a.also_bought(item, n))

    # ================================================================ trends
    def trends_page(self) -> None:
        a = self.app.analytics
        ui.line_chart(a.monthly_activity(), "month", "baskets", "Baskets per month")
        left, right = st.columns(2)
        with left:
            ui.bar_chart(a.weekday_activity(), "weekday", "baskets", "Baskets by day of the week",
                         horizontal=False, order=None)
        with right:
            ui.bar_chart(a.basket_size_distribution(), "basket_size", "baskets",
                         "Basket size (distinct items)", horizontal=False, order=None)
        ui.metrics(a.basket_size_stats(), columns=5)
        with st.expander("Busiest days"):
            ui.table(a.daily_activity().sort_values("baskets", ascending=False).head(20))

    # ======================================================= recommendations
    def recommendations_page(self) -> None:
        graph = self.app.graph
        ui.metrics(graph.summary())
        c1, c2, c3 = st.columns(3)
        ranking = c1.radio("Rank by", list(RANKINGS), horizontal=True, key="ranking")
        k = c2.slider("Results", 3, 30, self.app.top_k)
        min_count = c3.number_input("Minimum baskets together", min_value=1,
                                    value=self.app.min_pair_count)
        st.caption(f"**{ranking}**: {RANKINGS[ranking].description}")
        recommend, strongest, central, related = st.tabs(
            ["Recommend for an item", "Strongest pairs", "Most connected", "Related (BFS)"])
        with recommend:
            item = self._item_choice("Customers who bought", "rec_item")
            frame = graph.to_frame(graph.recommend(item, k, ranking, int(min_count)))
            ui.bar_chart(frame, "also_bought", ranking if ranking != "count" else
                         "baskets_together", f"Also bought with '{item}' (by {ranking})")
            ui.table(frame)
        with strongest:
            frame = graph.to_frame(graph.strongest_pairs(k, ranking, int(min_count)))
            ui.table(frame.assign(pair=frame["item"] + " + " + frame["also_bought"]))
        with central:
            ui.table(graph.centrality(k))
        with related:
            item = self._item_choice("Start item", "bfs_item")
            hops = st.slider("Maximum steps", 1, 5, 2)
            found = graph.related_within(item, hops, int(min_count))
            ui.table([{"item": name, "steps": steps} for name, steps in found.items()],
                     height=400)

    # =================================================================== SQL
    def sql_page(self) -> None:
        name = st.selectbox("Example query", list(EXAMPLE_QUERIES))
        st.code(EXAMPLE_QUERIES[name].strip(), language="sql")
        ui.table([dict(row) for row in self.app.repository.run_read_only_query(
            EXAMPLE_QUERIES[name])])
        st.divider()
        sql = st.text_area("Your own query (read-only: changes are blocked by SQLite)",
                           "SELECT COUNT(*) AS baskets FROM baskets")
        if st.button("Run query"):
            rows = self.app.repository.run_read_only_query(sql)
            self.app.logger.log_action("sql_query", source="dashboard", rows=len(rows))
            ui.table([dict(row) for row in rows])

    # ======================================================= charts / exports
    def exports_page(self) -> None:
        app = self.app
        left, right = st.columns(2)
        if left.button("Create PNG charts", type="primary"):
            with st.spinner("Drawing charts..."):
                st.session_state["chart_paths"] = [str(path) for path in app.charts.create_all(
                    app.analytics, app.graph, n=app.top_k)]
            app.logger.log_action("create_charts", source="dashboard")
        if right.button("Create Excel report"):
            path = app.exporter.export_full_report(app.analytics, app.graph, app.top_k,
                                                   app.min_pair_count, app.last_cleaning)
            st.session_state["report_path"] = str(path)
            app.logger.log_action("export", source="dashboard", path=str(path))
        if "report_path" in st.session_state:
            report = Path(st.session_state["report_path"])
            right.download_button("Download Excel report", report.read_bytes(),
                                  file_name=report.name)
        ui.csv_download(app.analytics.lines, "all_basket_lines.csv", "Download all records (CSV)")
        paths = st.session_state.get("chart_paths", [])
        for row_start in range(0, len(paths), 2):
            for column, path in zip(st.columns(2), paths[row_start:row_start + 2],
                                    strict=False):
                column.image(path, width="stretch")
        if paths:
            st.caption(f"Saved in {Path(paths[0]).parent}")

    # ================================================================== load
    def load_page(self) -> None:
        columns = ", ".join(self.app.config.required_columns)
        st.write(f"Any CSV with the columns **{columns}** can be loaded (set in config.yaml). "
                 "Loading replaces all data in the database.")
        upload = st.file_uploader("Upload a CSV", type="csv")
        default = self.app.config.path("raw_data")
        if st.button(f"Load {'the uploaded file' if upload else default.name}", type="primary"):
            with st.spinner("Loading, cleaning and storing..."):
                result = self.app.load_dataset(self._save_upload(upload) if upload else None)
            st.success(f"Loaded {result.report.baskets:,} baskets.")
            ui.table(pd.DataFrame(result.report.summary_rows(), columns=["step", "value"]))

    @staticmethod
    def _save_upload(upload) -> Path:
        """Write the uploaded bytes to a temporary file the loader can read."""
        handle, name = tempfile.mkstemp(suffix=".csv")
        with os.fdopen(handle, "wb") as file:
            file.write(upload.getvalue())
        return Path(name)


def main() -> None:
    config_path = os.environ.get(CONFIG_ENV, str(DEFAULT_CONFIG_PATH))
    try:
        app = get_app(config_path)
    except BasketAppError as exc:
        st.error(f"Start-up error: {exc}")
        return
    Dashboard(app).render()


main()
