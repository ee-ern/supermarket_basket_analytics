"""Web dashboard (Streamlit): the system's user interface.

Run with:   python src/main.py      (or: streamlit run src/ui/dashboard.py)

Every page only collects input, calls a BasketApp component and shows the
result - no SQL or analysis lives here. Pages are methods of Dashboard,
listed once with their icon and description.
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

# `streamlit run` executes this file directly, so make the project importable.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import __version__  # noqa: E402
from src.algorithms import RANKINGS  # noqa: E402
from src.app import BasketApp  # noqa: E402
from src.core import BasketAppError, ConfigManager  # noqa: E402
from src.core.config_manager import DEFAULT_CONFIG_PATH  # noqa: E402
from src.data import DataLoader  # noqa: E402
from src.db import EXAMPLE_QUERIES  # noqa: E402
from src.services import BasketFilter  # noqa: E402
from src.ui import web_components as ui  # noqa: E402

CONFIG_ENV = "BASKET_CONFIG"      # optional: path to another config.yaml (used by tests)
# A pair quoted as a "key finding" must appear in at least this share of all
# baskets, so the headline is not based on a handful of baskets (lift is
# unreliable for very rare pairs). A share, not a count, so it suits any dataset.
FINDINGS_MIN_SHARE = 0.001


@dataclass(frozen=True)
class Page:
    title: str
    icon: str            # Material icon name shown in the sidebar
    description: str
    render: Callable[[], None]


@st.cache_resource(on_release=BasketApp.close)
def get_app(config_path: str) -> BasketApp:
    """One BasketApp for the whole session (Streamlit re-runs this file on every click).

    on_release closes the database connection when Streamlit drops the cached app.
    """
    app = BasketApp(ConfigManager(config_path))
    if not app.has_data():
        app.load_dataset()
    return app


class Dashboard:
    """One method per page; the sidebar picks which one runs."""

    def __init__(self, app: BasketApp) -> None:
        self.app = app
        pages = [
            Page("Overview", "dashboard", "Headline numbers, trends and key findings.",
                 self.overview),
            Page("Filter & analyse", "filter_alt",
                 "Combine criteria to focus on a part of the data, then download it.",
                 self.filter_page),
            Page("Search records (SQL)", "search",
                 "Look up basket lines with a parameterised SQL search.", self.search_page),
            Page("Manage baskets", "edit_note",
                 "Add, edit or delete baskets. Changes are saved and every page updates.",
                 self.manage_page),
            Page("Items & members", "leaderboard",
                 "What sells most and least, who shops most, and what is bought together.",
                 self.insights_page),
            Page("Trends", "trending_up", "Activity over months and weekdays, and basket sizes.",
                 self.trends_page),
            Page("Recommendations", "hub",
                 "\"Customers who bought this also bought...\" from the co-occurrence graph.",
                 self.recommendations_page),
            Page("SQL queries", "database", "Ready-made example queries, or write your own.",
                 self.sql_page),
            Page("Charts & exports", "download", "Save charts, Excel reports and CSV files.",
                 self.exports_page),
            Page("Load data", "upload_file", "Load the dataset again, or upload another CSV.",
                 self.load_page),
        ]
        self.pages = {page.title: page for page in pages}

    # ================================================================ layout
    def render(self) -> None:
        st.set_page_config(page_title="Basket Analytics", page_icon=":material/shopping_cart:",
                           layout="wide")
        ui.apply_style()
        page = self.pages[self._sidebar()]
        if st.session_state.get("last_page") != page.title:          # log each page visit once
            st.session_state["last_page"] = page.title
            self.app.logger.log_action("open_page", page=page.title)
        ui.page_header(page.title, page.description)
        self._show_flash()
        try:
            if page.title != "Load data" and not self.app.has_data():
                raise BasketAppError("The database is empty. Open 'Load data' first.")
            page.render()
        except BasketAppError as exc:          # expected problems: show, never crash
            st.error(str(exc), icon=":material/error:")
            self.app.logger.warning(f"Dashboard error: {exc}")

    def _sidebar(self) -> str:
        with st.sidebar:
            st.markdown("## :material/shopping_cart: Basket Analytics")
            counts = self.app.repository.summary_counts()
            st.caption(f"**{counts['baskets']:,}** baskets · **{counts['members']:,}** members · "
                       f"**{counts['items']:,}** items")
            choice = st.radio("Go to", list(self.pages), key="page", label_visibility="collapsed",
                              format_func=lambda t: f":material/{self.pages[t].icon}: {t}")
            st.divider()
            st.caption(f"Version {__version__} · data saved in SQLite")
        return choice

    def _done(self, action: str, message: str, **details: object) -> None:
        """Confirm and log a change. The message is kept for the next page refresh,
        so it is still shown after st.rerun() (a 'flash' message)."""
        st.session_state["flash"] = message
        st.toast(message, icon=":material/check_circle:")
        self.app.logger.log_action(action, source="dashboard", **details)

    def _logged(self, action: str, **details: object) -> Callable[[], None]:
        """A callback that records a user action (used by download buttons)."""
        return lambda: self.app.logger.log_action(action, source="dashboard", **details)

    @staticmethod
    def _show_flash() -> None:
        message = st.session_state.pop("flash", None)
        if message:
            st.success(message, icon=":material/check_circle:")

    def _item_choice(self, label: str, key: str, allow_new: bool = False) -> str | None:
        """Pick an item from those in the data (optionally type a new one)."""
        items = self.app.graph.items()
        if allow_new:
            return st.selectbox(label, items, index=None, key=key, accept_new_options=True,
                                placeholder="Choose or type an item...")
        default = self.app.analytics.top_items(1)["item_name"].iloc[0]
        return st.selectbox(label, items, index=items.index(default), key=key)

    # ============================================================== overview
    def overview(self) -> None:
        a = self.app.analytics
        o = a.overview()
        ui.metrics({"baskets": o["baskets"], "members": o["members"], "items": o["items"],
                    "basket_lines": o["basket_lines"]},
                   help_text={"baskets": "A basket = one member's purchases on one day.",
                              "basket_lines": "One line per item in a basket."})
        ui.metrics({"units_bought": o["total_quantity"],
                    "avg_items_per_basket": o["avg_items_per_basket"],
                    "avg_baskets_per_member": o["avg_baskets_per_member"],
                    "months_covered": len(a.available_range()["months"])})
        st.caption(f"Data from {o['first_date']} to {o['last_date']}.")
        st.subheader("Key findings")
        ui.insights(self._key_findings())
        left, right = st.columns(2)
        with left, st.container(border=True):
            ui.line_chart(a.monthly_activity(), "month", "baskets", "Baskets per month")
        with right, st.container(border=True):
            ui.bar_chart(a.top_items(), "item_name", "baskets", "Most purchased items")
        if self.app.last_cleaning is not None:
            with st.expander("Cleaning report (last load)", icon=":material/cleaning_services:"):
                ui.table(pd.DataFrame(self.app.last_cleaning.summary_rows(),
                                      columns=["step", "value"]))

    def _key_findings(self) -> list[str]:
        """Plain-language findings, all computed from the current data."""
        a, graph = self.app.analytics, self.app.graph
        monthly = a.monthly_activity()
        busiest = monthly.loc[monthly["baskets"].idxmax()]
        top = a.top_items(1).iloc[0]
        sizes = a.basket_size_distribution()
        common = sizes.loc[sizes["baskets"].idxmax()]
        findings = [
            f"**{top['item_name']}** is the most popular item, in "
            f"{top['basket_share_pct']:.1f}% of baskets.",
            f"Most baskets hold **{int(common['basket_size'])} items** "
            f"({common['share_pct']:.0f}% of all baskets).",
            f"The busiest month was **{busiest['month']}** with {busiest['baskets']:,} baskets.",
        ]
        min_baskets = max(self.app.min_pair_count, int(graph.basket_count * FINDINGS_MIN_SHARE))
        strongest = graph.strongest_pairs(1, "lift", min_baskets)
        if strongest:
            findings.append(RANKINGS["lift"].explain(strongest[0]))
        return findings

    # ================================================================ filter
    def filter_page(self) -> None:
        coverage = self.app.analytics.available_range()
        largest = int(self.app.analytics.basket_size_stats()["max"])
        with st.form("filter"):
            c1, c2, c3 = st.columns(3)
            member = c1.number_input("Member number", min_value=0, step=1, value=0,
                                     help="0 = any member")
            item = c2.text_input("Item name contains", placeholder="e.g. milk")
            dates = c3.date_input("Date range", value=(), min_value=coverage["first_date"],
                                  max_value=coverage["last_date"])
            c4, c5, c6 = st.columns(3)
            year = c4.selectbox("Year", ["Any", *coverage["years"]])
            month = c5.selectbox("Month", ["Any", *range(1, 13)])
            sizes = c6.slider("Basket size (items)", 1, largest, (1, largest))
            submitted = st.form_submit_button("Apply filters", type="primary",
                                              icon=":material/filter_alt:")
        if not submitted:
            st.info("Set any criteria above and press **Apply filters**. "
                    "Empty fields are ignored; criteria combine with AND.")
            return
        criteria = BasketFilter(
            member_id=int(member) or None, item=item or None,
            date_from=dates[0] if len(dates) >= 1 else None,
            date_to=dates[1] if len(dates) == 2 else None,
            year=None if year == "Any" else int(year),
            month=None if month == "Any" else int(month),
            min_size=sizes[0] if sizes[0] > 1 else None,
            max_size=sizes[1] if sizes[1] < largest else None)
        self._show_filter_result(criteria)

    def _show_filter_result(self, criteria: BasketFilter) -> None:
        result = self.app.analytics.filter(criteria)
        self.app.logger.log_action("filter", source="dashboard", criteria=criteria.describe())
        st.subheader(f"Matches for: {criteria.describe()}")
        ui.metrics(self.app.analytics.filter_summary(criteria), columns=5)
        if result.empty:
            st.warning("Nothing matches these criteria. Try removing one.")
            return
        rows_tab, items_tab = st.tabs([":material/table: Rows", ":material/bar_chart: Top items"])
        with rows_tab:
            ui.table(result, height=420)
            ui.csv_download(result, "filtered_basket_lines.csv", "Download these rows (CSV)",
                            on_click=self._logged("download", file="filtered_basket_lines.csv",
                                                  criteria=criteria.describe()))
        with items_tab:
            top = (self.app.analytics.item_frequencies(result)
                   .sort_values("baskets", ascending=False).head(self.app.top_k))
            ui.bar_chart(top, "item_name", "baskets", "Most common items in this selection")

    # ================================================================ search
    def search_page(self) -> None:
        with st.form("search"):
            c1, c2, c3, c4 = st.columns(4)
            member = c1.number_input("Member number", min_value=0, step=1, value=0,
                                     help="0 = any member")
            item = c2.text_input("Item name contains", placeholder="e.g. yogurt")
            date_from = c3.date_input("From", value=None)
            date_to = c4.date_input("To", value=None)
            limit = st.slider("Maximum rows", 10, 5000, 500, step=10)
            submitted = st.form_submit_button("Search", type="primary", icon=":material/search:")
        if not submitted:
            st.info("Fill in any fields and press **Search**. Leave everything empty to list all.")
            return
        rows = self.app.repository.search(member_id=int(member) or None, item=item or None,
                                          date_from=date_from, date_to=date_to, limit=limit)
        self.app.logger.log_action("search_records", source="dashboard", rows=len(rows))
        st.caption(f"{len(rows):,} rows found (showing at most {limit:,}).")
        ui.table([dict(row) for row in rows], height=450)

    # ================================================================== CRUD
    def manage_page(self) -> None:
        left, right = st.columns([1, 2], gap="large")
        with left:
            member = self._member_panel()
        with right:
            basket_id = self._choose_basket(member)
            if basket_id is not None:
                self._basket_editor(basket_id)

    def _member_panel(self) -> int:
        with st.container(border=True):
            st.markdown("**1. Choose a member**")
            first = int(self.app.analytics.purchases_per_member()["member_id"].min())
            member = int(st.number_input("Member number", min_value=1, step=1, value=first))
            with st.form("new_basket", border=False):
                st.markdown("**Start a new basket**")
                day = st.date_input("Purchase date")
                if st.form_submit_button("Create basket", icon=":material/add_shopping_cart:"):
                    basket_id = self.app.repository.add_basket(member, day)
                    st.session_state["basket_choice"] = basket_id
                    self._done("add_basket", f"Created basket {basket_id} for member {member}.",
                               basket_id=basket_id)
                    self._show_flash()
        return member

    def _choose_basket(self, member: int) -> int | None:
        baskets = {row["basket_id"]: row for row in
                   self.app.repository.get_member_baskets(member)}
        if not baskets:
            st.info(f"Member {member} has no baskets yet. Create one on the left.")
            return None
        if st.session_state.get("basket_choice") not in baskets:
            st.session_state["basket_choice"] = next(iter(baskets))
        return st.selectbox(
            "**2. Choose a basket**", list(baskets), key="basket_choice",
            format_func=lambda b: f"Basket #{b} · {baskets[b]['purchase_date']} · "
                                  f"{baskets[b]['distinct_items']} items")

    def _basket_editor(self, basket_id: int) -> None:
        basket = self.app.repository.get_basket(basket_id)
        with st.container(border=True):
            st.markdown(f"**Basket #{basket_id}** · member {basket['member_id']} · "
                        f"{basket['purchase_date']}")
            if basket["items"]:
                self._edit_items(basket_id, basket["items"])
            else:
                st.caption("This basket is empty. Add an item below.")
            self._add_item_form(basket_id)
        with st.expander("Change the date or delete this basket", icon=":material/warning:"):
            self._danger_zone(basket_id)

    def _edit_items(self, basket_id: int, items: list[dict]) -> None:
        table = pd.DataFrame(items).assign(remove=False)
        edited = st.data_editor(
            table, hide_index=True, width="stretch", key=f"editor_{basket_id}",
            disabled=["item_name"],
            column_config={
                "item_name": st.column_config.TextColumn("Item"),
                "quantity": st.column_config.NumberColumn("Quantity", min_value=1, step=1),
                "remove": st.column_config.CheckboxColumn("Remove?")})
        if st.button("Save changes", type="primary", icon=":material/save:"):
            changes = self.apply_basket_edits(basket_id, table, edited)
            if changes:
                self._done("edit_basket", " ".join(changes), basket_id=basket_id)
                # Forget the editor's remembered edits: rows may have moved after a removal.
                st.session_state.pop(f"editor_{basket_id}", None)
                st.rerun()
            st.info("Nothing to save: no quantity changed and nothing was ticked.")

    def apply_basket_edits(self, basket_id: int, original: pd.DataFrame,
                           edited: pd.DataFrame) -> list[str]:
        """Save the differences between the original and edited item tables."""
        repo, changes = self.app.repository, []
        for (_, before), (_, after) in zip(original.iterrows(), edited.iterrows(), strict=True):
            item = before["item_name"]
            if bool(after["remove"]):
                repo.remove_item(basket_id, item)
                changes.append(f"Removed {item}.")
            elif int(after["quantity"]) != int(before["quantity"]):
                repo.update_quantity(basket_id, item, int(after["quantity"]))
                changes.append(f"{item}: quantity {int(after['quantity'])}.")
        return changes

    def _add_item_form(self, basket_id: int) -> None:
        c1, c2, c3 = st.columns([3, 1, 1], vertical_alignment="bottom")
        with c1:
            item = self._item_choice("Add an item", f"add_item_{basket_id}", allow_new=True)
        quantity = c2.number_input("Qty", min_value=1, step=1, value=1, key=f"qty_{basket_id}")
        if c3.button("Add", icon=":material/add:", key=f"add_{basket_id}"):
            if not item:
                raise BasketAppError("Choose or type an item first.")
            total = self.app.repository.add_item(basket_id, item, int(quantity))
            self._done("add_item", f"{item}: quantity in basket is now {total}.",
                       basket_id=basket_id, item=item)
            st.rerun()

    def _danger_zone(self, basket_id: int) -> None:
        c1, c2 = st.columns(2)
        new_date = c1.date_input("New date", key=f"date_{basket_id}")
        if c1.button("Change date", key=f"move_{basket_id}"):
            self.app.repository.update_basket_date(basket_id, new_date)
            self._done("update_basket_date", f"Basket {basket_id} moved to {new_date}.",
                       basket_id=basket_id)
            st.rerun()
        sure = c2.checkbox("Yes, delete this basket and its items", key=f"sure_{basket_id}")
        if c2.button("Delete basket", type="primary", icon=":material/delete:",
                     key=f"delete_{basket_id}", disabled=not sure):
            self.app.repository.delete_basket(basket_id)
            st.session_state.pop("basket_choice", None)
            self._done("delete_basket", f"Deleted basket {basket_id}.", basket_id=basket_id)
            st.rerun()

    # ============================================================== insights
    def insights_page(self) -> None:
        a = self.app.analytics
        n = st.slider("How many results", 5, 50, self.app.top_k)
        items_tab, members_tab, pairs_tab, also_tab = st.tabs(
            [":material/inventory_2: Items", ":material/group: Members",
             ":material/link: Item pairs", ":material/add_shopping_cart: Also bought"])
        with items_tab:
            left, right = st.columns(2)
            with left, st.container(border=True):
                ui.bar_chart(a.top_items(n), "item_name", "baskets", f"Top {n} items")
            with right, st.container(border=True):
                ui.bar_chart(a.bottom_items(n), "item_name", "baskets", f"Bottom {n} items",
                             order="ascending")
        with members_tab:
            ui.metrics(a.member_purchase_summary(), columns=5)
            members = a.most_active_members(n).assign(member=lambda d: d["member_id"].astype(str))
            ui.bar_chart(members, "member", "baskets", f"Top {n} most active members")
        with pairs_tab:
            pairs = a.common_pairs(n)
            ui.bar_chart(pairs.assign(pair=pairs["item_a"] + " + " + pairs["item_b"]),
                         "pair", "baskets", f"Top {n} item pairs")
        with also_tab:
            item = self._item_choice("Customers who bought...", "also_item")
            ui.table(a.also_bought(item, n))

    # ================================================================ trends
    def trends_page(self) -> None:
        a = self.app.analytics
        with st.container(border=True):
            ui.line_chart(a.monthly_activity(), "month", "baskets", "Baskets per month")
        left, right = st.columns(2)
        with left, st.container(border=True):
            ui.bar_chart(a.weekday_activity(), "weekday", "baskets", "Baskets by day of the week",
                         horizontal=False, order=None)
        with right, st.container(border=True):
            ui.bar_chart(a.basket_size_distribution(), "basket_size", "baskets",
                         "Basket size (distinct items)", horizontal=False, order=None)
        ui.metrics(a.basket_size_stats(), columns=5)
        with st.expander("Busiest days", icon=":material/calendar_month:"):
            ui.table(a.daily_activity().sort_values("baskets", ascending=False).head(20))

    # ======================================================= recommendations
    def recommendations_page(self) -> None:
        graph = self.app.graph
        ui.metrics(graph.summary())
        with st.container(border=True):
            c1, c2, c3 = st.columns(3)
            ranking = c1.segmented_control("Rank by", list(RANKINGS), default="lift",
                                           key="ranking") or "lift"
            k = c2.slider("Results", 3, 30, self.app.top_k)
            min_count = int(c3.number_input("Minimum baskets together", min_value=1,
                                            value=self.app.min_pair_count,
                                            help="Ignore pairs seen in fewer baskets: "
                                                 "lift is unreliable for very rare pairs."))
            st.caption(f"**{ranking}**: {RANKINGS[ranking].description}")
        recommend, strongest, central, related = st.tabs(
            [":material/recommend: For an item", ":material/link: Strongest pairs",
             ":material/hub: Most connected", ":material/account_tree: Related (BFS)"])
        with recommend:
            self._recommend_for_item(ranking, k, min_count)
        with strongest:
            frame = graph.to_frame(graph.strongest_pairs(k, ranking, min_count))
            ui.table(frame.assign(pair=frame["item"] + " + " + frame["also_bought"]))
        with central:
            ui.table(graph.centrality(k))
        with related:
            item = self._item_choice("Start item", "bfs_item")
            hops = st.slider("Maximum steps", 1, 5, 2)
            found = graph.related_within(item, hops, min_count)
            st.caption(f"{len(found):,} items reachable within {hops} steps.")
            ui.table([{"item": name, "steps": steps} for name, steps in found.items()],
                     height=400)

    def _recommend_for_item(self, ranking: str, k: int, min_count: int) -> None:
        graph = self.app.graph
        item = self._item_choice("Customers who bought", "rec_item")
        results = graph.recommend(item, k, ranking, min_count)
        if not results:
            st.warning("No pairs reach the minimum number of baskets. Lower it above.")
            return
        st.success(RANKINGS[ranking].explain(results[0]), icon=":material/lightbulb:")
        frame = graph.to_frame(results)
        value = "baskets_together" if ranking == "count" else ranking
        ui.bar_chart(frame, "also_bought", value, f"Also bought with '{item}' (by {ranking})")
        ui.table(frame)

    # =================================================================== SQL
    def sql_page(self) -> None:
        name = st.selectbox("Example query", list(EXAMPLE_QUERIES))
        left, right = st.columns([2, 3])
        left.code(EXAMPLE_QUERIES[name].strip(), language="sql")
        with right:
            ui.table([dict(row) for row in self.app.repository.run_read_only_query(
                EXAMPLE_QUERIES[name])], height=350)
        st.subheader("Write your own query")
        sql = st.text_area("SQL (read-only: SQLite blocks any change)",
                           "SELECT COUNT(*) AS baskets FROM baskets")
        if st.button("Run query", icon=":material/play_arrow:"):
            rows = self.app.repository.run_read_only_query(sql)
            self.app.logger.log_action("sql_query", source="dashboard", rows=len(rows))
            ui.table([dict(row) for row in rows])

    # ======================================================= charts / exports
    def exports_page(self) -> None:
        charts, report, data = st.columns(3)
        with charts, st.container(border=True):
            st.markdown("**:material/insert_chart: Charts**  \nSix PNG charts for reports.")
            if st.button("Create PNG charts", type="primary"):
                self._create_charts()
        with report, st.container(border=True):
            st.markdown("**:material/table_view: Excel report**  \nOne sheet per analysis.")
            if st.button("Create Excel report"):
                self._create_report()
            if "report_path" in st.session_state:
                path = Path(st.session_state["report_path"])
                st.download_button("Download report", path.read_bytes(), file_name=path.name,
                                   icon=":material/download:",
                                   on_click=self._logged("download", file=path.name))
        with data, st.container(border=True):
            st.markdown("**:material/description: All records**  \nEvery basket line as CSV.")
            ui.csv_download(self.app.analytics.lines, "all_basket_lines.csv",
                            on_click=self._logged("download", file="all_basket_lines.csv"))
        self._chart_gallery()

    def _create_charts(self) -> None:
        app = self.app
        with st.spinner("Drawing charts..."):
            paths = app.charts.create_all(app.analytics, app.graph, n=app.top_k)
        st.session_state["chart_paths"] = [str(path) for path in paths]
        app.logger.log_action("create_charts", source="dashboard")

    def _create_report(self) -> None:
        app = self.app
        path = app.exporter.export_full_report(app.analytics, app.graph, app.top_k,
                                               app.min_pair_count, app.last_cleaning)
        st.session_state["report_path"] = str(path)
        app.logger.log_action("export", source="dashboard", path=str(path))

    @staticmethod
    def _chart_gallery() -> None:
        paths = st.session_state.get("chart_paths", [])
        for row_start in range(0, len(paths), 2):
            for column, path in zip(st.columns(2), paths[row_start:row_start + 2], strict=False):
                column.image(path, width="stretch")
        if paths:
            st.caption(f"Saved in {Path(paths[0]).parent}")

    # ================================================================== load
    def load_page(self) -> None:
        columns = self.app.config.required_columns
        st.info(f"A CSV needs the columns **{', '.join(columns)}** (set in config.yaml). "
                "Loading **replaces** all data in the database, including any edits.",
                icon=":material/info:")
        upload = st.file_uploader("Upload a CSV (optional)", type="csv")
        path = self._save_upload(upload) if upload else self.app.config.path("raw_data")
        st.markdown(f"**Preview of {upload.name if upload else path.name}**")
        ui.table(DataLoader(path, columns).load().head(8))
        if st.button("Load this file", type="primary", icon=":material/upload:"):
            with st.spinner("Loading, cleaning and storing..."):
                result = self.app.load_dataset(path)
            self._done("load_dataset", f"Loaded {result.report.baskets:,} baskets.")
            self._show_flash()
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


if __name__ == "__main__":        # Streamlit runs the file as __main__
    main()
