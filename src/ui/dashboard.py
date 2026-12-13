# Streamlit dashboard. Run it with: python src/main.py

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import __version__  # noqa: E402
from src.algorithms import RANKINGS  # noqa: E402
from src.app import BasketApp  # noqa: E402
from src.core import BasketAppError, ConfigManager  # noqa: E402
from src.core.config_manager import DEFAULT_CONFIG_PATH  # noqa: E402
from src.services import BasketAnalytics, BasketFilter  # noqa: E402
from src.ui import charts  # noqa: E402
from src.ui import web_components as ui  # noqa: E402

CONFIG_ENV = "BASKET_CONFIG"      # optional: path to another config.yaml (used by tests)
BASKET_LIST_LIMIT = 300


@dataclass(frozen=True)
class Page:
    title: str
    icon: str            # Material icon name shown in the sidebar
    description: str
    render: Callable[[], None]


@st.cache_resource(on_release=BasketApp.close)
def get_app(config_path: str) -> BasketApp:
    # created once; Streamlit reruns this file on every click
    app = BasketApp(ConfigManager(config_path))
    if not app.has_data():
        app.load_dataset()
    return app


def nav_key(title: str) -> str:
    # 'Manage baskets' -> 'nav_manage_baskets'
    return "nav_" + "_".join("".join(c if c.isalnum() else " " for c in title.lower()).split())


def show(chart: object) -> None:
    st.altair_chart(chart, width="stretch")


class Dashboard:
    def __init__(self, app: BasketApp) -> None:
        self.app = app
        pages = [
            Page("Dashboard", "space_dashboard",
                 "Sales, trends, products and customers. Use the filters on the left; "
                 "every chart and export follows them.", self.dashboard_page),
            Page("Recommendations", "hub",
                 "\"Customers who bought this also bought...\" from the co-occurrence graph.",
                 self.recommendations_page),
            Page("Manage baskets", "shopping_basket",
                 "Find, create, edit and delete baskets. Changes are saved straight away.",
                 self.manage_page),
        ]
        self.pages = {page.title: page for page in pages}

    def render(self) -> None:
        st.set_page_config(page_title="Basket Analytics", page_icon=":material/shopping_cart:",
                           layout="wide")
        ui.apply_style()
        page = self.pages[self._sidebar()]
        if st.session_state.get("last_page") != page.title:          # log each page visit once
            st.session_state["last_page"] = page.title
            self.app.logger.log_action("open_page", page=page.title)
        self._show_flash()
        try:
            if not self.app.has_data():
                raise BasketAppError("The database is empty. Run: python src/main.py --reload")
            page.render()
        except BasketAppError as exc:          # expected problems: show, never crash
            st.error(str(exc), icon=":material/error:")
            self.app.logger.warning(f"Dashboard error: {exc}")

    def _sidebar(self) -> str:
        st.session_state.setdefault("page", next(iter(self.pages)))
        with st.sidebar:
            st.markdown("### :material/shopping_cart: Basket Analytics")
            for title, page in self.pages.items():
                if st.button(title, icon=f":material/{page.icon}:", key=nav_key(title),
                             type="tertiary", width="stretch"):
                    st.session_state["page"] = title
            if st.session_state["page"] == "Dashboard":
                st.divider()
                self._filter_controls()
            st.divider()
            counts = self.app.repository.summary_counts()
            st.caption(f"{counts['baskets']:,} baskets · {counts['members']:,} members · "
                       f"{counts['items']:,} items  \nVersion {__version__}")
        ui.highlight_nav(nav_key(st.session_state["page"]))
        return st.session_state["page"]

    def _done(self, action: str, message: str, **details: object) -> None:
        # log a change and show the message after the rerun
        st.session_state["flash"] = message
        self.app.logger.log_action(action, source="dashboard", **details)

    def _logged(self, action: str, **details: object) -> Callable[[], None]:
        return lambda: self.app.logger.log_action(action, source="dashboard", **details)

    @staticmethod
    def _show_flash() -> None:
        message = st.session_state.pop("flash", None)
        if message:
            st.toast(message, icon=":material/check_circle:")

    def _item_choice(self, label: str, key: str) -> str:
        items = self.app.graph.items()
        default = self.app.analytics.top_items(1)["item_name"].iloc[0]
        return st.selectbox(label, items, index=items.index(default), key=key)

    # ---------- dashboard ----------

    def _filter_defaults(self) -> dict[str, object]:
        largest = int(self.app.analytics.basket_size_stats()["max"])
        return {"f_dates": (), "f_year": "All", "f_month": "All", "f_member": 0,
                "f_item": "", "f_size": (1, largest)}

    def _filter_controls(self) -> None:
        coverage = self.app.analytics.available_range()
        defaults = self._filter_defaults()
        for key, value in defaults.items():
            st.session_state.setdefault(key, value)
        st.markdown("**:material/filter_alt: Filters**")
        st.date_input("Date range", min_value=coverage["first_date"],
                      max_value=coverage["last_date"], key="f_dates")
        c1, c2 = st.columns(2)
        c1.selectbox("Year", ["All", *coverage["years"]], key="f_year")
        c2.selectbox("Month", ["All", *range(1, 13)], key="f_month",
                     format_func=lambda m: m if m == "All" else date(2000, m, 1).strftime("%b"))
        st.number_input("Member number", min_value=0, step=1, key="f_member",
                        help="0 = all members")
        st.text_input("Item name contains", placeholder="e.g. milk", key="f_item")
        st.slider("Basket size (items)", 1, defaults["f_size"][1], key="f_size")
        st.button("Clear filters", icon=":material/filter_alt_off:", width="stretch",
                  on_click=self._clear_filters, args=(defaults,))

    @staticmethod
    def _clear_filters(defaults: dict[str, object]) -> None:
        # write the defaults back so every widget shows them again
        for key, value in defaults.items():
            st.session_state[key] = value

    def _criteria(self) -> BasketFilter:
        s = st.session_state
        dates = s.get("f_dates") or ()
        largest = int(self.app.analytics.basket_size_stats()["max"])
        low, high = s.get("f_size", (1, largest))
        criteria = BasketFilter(
            member_id=int(s["f_member"]) if s.get("f_member") else None,
            item=(s.get("f_item") or "").strip() or None,
            date_from=dates[0] if len(dates) >= 1 else None,
            date_to=dates[1] if len(dates) == 2 else None,
            year=None if s.get("f_year", "All") == "All" else int(s["f_year"]),
            month=None if s.get("f_month", "All") == "All" else int(s["f_month"]),
            min_size=low if low > 1 else None,
            max_size=high if high < largest else None)
        criteria.validate()
        return criteria

    def dashboard_page(self) -> None:
        criteria = self._criteria()
        analytics, graph = self.app.selection(criteria)
        title, export = st.columns([4, 1], vertical_alignment="bottom")
        title.title("Dashboard")
        title.caption("Showing **all baskets**." if not criteria.active()
                      else f"Filtered: **{criteria.describe()}**")
        self._export_menu(export, analytics, criteria)
        if analytics.lines.empty:
            st.warning("No baskets match these filters. Change or clear them in the sidebar.",
                       icon=":material/search_off:")
            return
        overview, trends, products, customers = st.tabs(
            [":material/insights: Overview", ":material/trending_up: Trends",
             ":material/category: Products", ":material/group: Customers"])
        with overview:
            self._overview_tab(analytics, graph)
        with trends:
            self._trends_tab(analytics)
        with products:
            self._products_tab(analytics)
        with customers:
            self._customers_tab(analytics)

    def _export_menu(self, column: st.delta_generator.DeltaGenerator,
                     analytics: BasketAnalytics, criteria: BasketFilter) -> None:
        with column.popover("Export", icon=":material/download:", width="stretch"):
            st.caption("Exports follow the current filters.")
            st.download_button("Excel report (all analyses)", lambda: self.app.report(criteria),
                               file_name="basket_report.xlsx", icon=":material/table_view:",
                               mime="application/vnd.openxmlformats-officedocument."
                                    "spreadsheetml.sheet",
                               on_click=self._logged("export_excel", filters=criteria.describe()),
                               width="stretch")
            ui.csv_download(analytics.lines, "basket_lines.csv", "Basket lines (CSV)",
                            on_click=self._logged("export_csv", filters=criteria.describe()))
            st.caption("To save a chart, hover over it and click :material/download: "
                       "**Download as PNG**. :material/table: **Show data** shows its numbers.")

    def _overview_tab(self, analytics: BasketAnalytics, graph: object) -> None:
        o = analytics.overview()
        ui.metrics({"baskets": o["baskets"], "members": o["members"], "items": o["items"],
                    "units": o["total_quantity"], "avg_basket": o["avg_items_per_basket"],
                    "avg_visits": o["avg_baskets_per_member"]}, columns=6,
                   help_text={"baskets": "A basket = one member's purchases on one day.",
                              "units": "Total quantity bought.",
                              "avg_basket": "Average number of different items per basket.",
                              "avg_visits": "Average number of baskets per member."})
        ui.insights(self._key_findings(analytics, graph))
        with st.container(border=True):
            show(charts.monthly_trend(analytics.monthly_activity()))
        left, right = st.columns([3, 2])
        with left, st.container(border=True):
            show(charts.top_items_bars(analytics.top_items(10)))
        with right, st.container(border=True):
            show(charts.basket_size_donut(analytics.basket_size_distribution()))
        cleaning = self.app.cleaning_tables()
        if cleaning:
            with st.expander("Data quality: how the raw CSV was cleaned",
                             icon=":material/cleaning_services:"):
                left, right = st.columns([3, 2])
                with left:
                    ui.table(cleaning["Cleaning"])
                if "Name fixes" in cleaning:
                    with right:
                        st.markdown("**Item names fixed**")
                        ui.table(cleaning["Name fixes"])

    def _key_findings(self, analytics: BasketAnalytics, graph: object) -> list[str]:
        monthly = analytics.monthly_activity()
        busiest = monthly.loc[monthly["baskets"].idxmax()]
        top = analytics.top_items(1).iloc[0]
        sizes = analytics.basket_size_distribution()
        common = sizes.loc[sizes["baskets"].idxmax()]
        findings = [
            f"**{top['item_name']}** is the most popular item, in "
            f"{top['basket_share_pct']:.1f}% of baskets.",
            f"Most baskets hold **{int(common['basket_size'])} items** "
            f"({common['share_pct']:.0f}% of all baskets).",
            f"The busiest month was **{busiest['month']}** with {busiest['baskets']:,} baskets.",
        ]
        concentration = analytics.item_concentration()
        if len(concentration) >= 20:
            share = concentration.loc[19, "cumulative_share_pct"]
            findings.append(f"The top 20 items make up **{share:.0f}%** of all purchases.")
        strongest = graph.strongest_pairs(1, "lift", self.app.reliable_min_count)
        if strongest:
            findings.append(RANKINGS["lift"].explain(strongest[0]))
        return findings

    @staticmethod
    def _trends_tab(analytics: BasketAnalytics) -> None:
        with st.container(border=True):
            show(charts.daily_trend(analytics.daily_activity()))
        left, right = st.columns([3, 2])
        with left, st.container(border=True):
            show(charts.activity_heatmap(analytics.activity_heatmap()))
        with right, st.container(border=True):
            show(charts.weekday_columns(analytics.weekday_activity()))
        monthly = analytics.monthly_activity()
        if monthly["month"].str[:4].nunique() > 1:
            with st.container(border=True):
                show(charts.year_comparison(monthly))

    def _products_tab(self, analytics: BasketAnalytics) -> None:
        n = st.slider("Items to show", 5, 25, self.app.top_k, key="n_items")
        left, right = st.columns(2)
        with left, st.container(border=True):
            show(charts.top_items_bars(analytics.top_items(n)))
        with right, st.container(border=True):
            show(charts.bottom_items_lollipop(analytics.bottom_items(n)))
        with st.container(border=True):
            show(charts.item_concentration(analytics.item_concentration()))
        left, right = st.columns([3, 2])
        with left, st.container(border=True):
            show(charts.pair_heatmap(analytics.pair_matrix(10)))
        with right, st.container(border=True):
            pairs = analytics.common_pairs(n)
            if pairs.empty:
                st.info("No item pairs in this selection.")
            else:
                show(charts.common_pairs_bars(pairs))

    def _customers_tab(self, analytics: BasketAnalytics) -> None:
        summary = analytics.member_purchase_summary()
        ui.metrics({"members": summary["members"], "mean_baskets": summary["mean"],
                    "median_baskets": summary["median"], "most_baskets": summary["max"]})
        left, right = st.columns(2)
        with left, st.container(border=True):
            show(charts.member_histogram(analytics.member_frequency()))
        with right, st.container(border=True):
            show(charts.member_bubbles(analytics.purchases_per_member()))
        left, right = st.columns([2, 3])
        with left, st.container(border=True):
            show(charts.top_members_bars(analytics.most_active_members(self.app.top_k)))
        with right, st.container(border=True):
            st.markdown("**All members**")
            members = analytics.purchases_per_member()
            ui.table(members, height=330)
            ui.csv_download(members, "members.csv", "Members (CSV)",
                            on_click=self._logged("export_csv", table="members"))

    # ---------- recommendations ----------

    def recommendations_page(self) -> None:
        ui.page_header("Recommendations", self.pages["Recommendations"].description)
        graph = self.app.graph
        ui.metrics(graph.summary())
        with st.container(border=True):
            c1, c2, c3 = st.columns(3)
            ranking = c1.segmented_control("Rank by", list(RANKINGS), default="lift",
                                           key="ranking") or "lift"
            k = c2.slider("Results", 3, 30, self.app.top_k)
            min_count = int(c3.number_input("Minimum baskets together", min_value=1,
                                            value=self.app.reliable_min_count,
                                            help="Ignore pairs seen in fewer baskets: "
                                                 "lift is unreliable for very rare pairs."))
            st.caption(f"**{ranking}**: {RANKINGS[ranking].description}")
        recommend, strongest, central, related, network = st.tabs(
            [":material/recommend: For an item", ":material/link: Strongest pairs",
             ":material/hub: Most connected", ":material/account_tree: Related (BFS)",
             ":material/scatter_plot: Network"])
        value = "baskets_together" if ranking == "count" else ranking
        with recommend:
            self._recommend_for_item(ranking, value, k, min_count)
        with strongest:
            frame = graph.to_frame(graph.strongest_pairs(k, ranking, min_count))
            if frame.empty:
                st.info("No pairs reach the minimum number of baskets.")
            else:
                pairs = frame.assign(also_bought=frame["item"] + " + " + frame["also_bought"])
                show(charts.recommendation_bars(pairs, value, "each other"))
                ui.table(frame)
        with central:
            top = pd.DataFrame(graph.centrality(k))
            left, right = st.columns([3, 2])
            with left:
                show(charts.central_items_bars(top))
            with right:
                ui.table(top)
        with related:
            item = self._item_choice("Start item", "bfs_item")
            hops = st.slider("Maximum steps", 1, 5, 2)
            found = graph.related_within(item, hops, min_count)
            st.caption(f"{len(found):,} items reachable within {hops} steps "
                       f"(pairs seen together in at least {min_count} baskets).")
            ui.table([{"item": name, "steps": steps} for name, steps in found.items()],
                     height=400)
        with network:
            show(charts.network(graph))

    def _recommend_for_item(self, ranking: str, value: str, k: int, min_count: int) -> None:
        item = self._item_choice("Customers who bought", "rec_item")
        results = self.app.graph.recommend(item, k, ranking, min_count)
        if not results:
            st.warning("No pairs reach the minimum number of baskets. Lower it above.")
            return
        st.success(RANKINGS[ranking].explain(results[0]), icon=":material/lightbulb:")
        frame = self.app.graph.to_frame(results)
        left, right = st.columns([3, 2])
        with left:
            show(charts.recommendation_bars(frame, value, item))
        with right:
            st.dataframe(frame.drop(columns="item"), hide_index=True, column_config={
                "also_bought": "Also bought",
                "baskets_together": st.column_config.NumberColumn("Together", format="%d"),
                "support": st.column_config.NumberColumn("Support", format="percent"),
                "confidence": st.column_config.NumberColumn("Confidence", format="percent"),
                "lift": st.column_config.NumberColumn("Lift", format="%.2f")})

    # ---------- manage baskets (CRUD) ----------

    def manage_page(self) -> None:
        heading, action = st.columns([4, 1], vertical_alignment="bottom")
        with heading:
            ui.page_header("Manage baskets", self.pages["Manage baskets"].description)
        if action.button("New basket", icon=":material/add_shopping_cart:", type="primary",
                         width="stretch"):
            self._new_basket_dialog()
        with st.container(border=True):
            c1, c2, c3 = st.columns([1, 2, 2])
            member = c1.number_input("Member number", min_value=0, step=1, key="m_member",
                                     help="0 = all members")
            item = c2.text_input("Contains item", placeholder="e.g. yogurt", key="m_item")
            dates = c3.date_input("Date range", value=(), key="m_dates")
        rows = self.app.repository.find_baskets(
            member_id=int(member) or None, item=item.strip() or None,
            date_from=dates[0] if len(dates) >= 1 else None,
            date_to=dates[1] if len(dates) == 2 else None, limit=BASKET_LIST_LIMIT)
        left, right = st.columns([3, 2], gap="large")
        with left:
            self._basket_list(rows)
        with right:
            basket_id = st.session_state.get("basket_id")
            basket = self.app.repository.get_basket(basket_id) if basket_id else None
            if basket is None:
                st.info("Select a basket in the list to see and edit it.",
                        icon=":material/touch_app:")
            else:
                self._basket_detail(basket)

    def _basket_list(self, rows: list) -> None:
        frame = pd.DataFrame([dict(r) for r in rows],
                             columns=["basket_id", "member_id", "purchase_date", "items",
                                      "units", "item_list"])
        shown = (f"Newest {BASKET_LIST_LIMIT} baskets shown; search to narrow the list."
                 if len(frame) == BASKET_LIST_LIMIT else f"{len(frame):,} baskets, newest first.")
        st.caption(f"{shown} Click a row to open it.")
        event = st.dataframe(
            frame, hide_index=True, height=520, width="stretch", on_select="rerun",
            selection_mode="single-row",
            key="basket_table",
            column_config={
                "basket_id": st.column_config.NumberColumn("Basket", format="#%d", width="small"),
                "member_id": st.column_config.NumberColumn("Member", format="%d", width="small"),
                "purchase_date": st.column_config.DateColumn("Date", format="D MMM YYYY"),
                "items": st.column_config.NumberColumn("Items", width="small"),
                "units": st.column_config.NumberColumn("Units", width="small"),
                "item_list": st.column_config.TextColumn("Products", width="large")})
        selected = event.selection.rows
        if selected:
            st.session_state["basket_id"] = int(frame.iloc[selected[0]]["basket_id"])

    def _basket_detail(self, basket: dict) -> None:
        basket_id = basket["basket_id"]
        with st.container(border=True):
            st.markdown(f"#### :material/shopping_basket: Basket #{basket_id}")
            day = pd.Timestamp(basket["purchase_date"]).strftime("%d %b %Y").lstrip("0")
            st.caption(f"Member **{basket['member_id']}** · {day}")
            items = basket["items"]
            if not items:
                st.info("This basket is empty. Add an item below.")
            for line in items:
                name, quantity = line["item_name"], line["quantity"]
                c1, c2, c3 = st.columns([5, 3, 1], vertical_alignment="center")
                c1.markdown(name)
                c2.number_input("Quantity", min_value=1, step=1, value=quantity,
                                key=f"qty_{basket_id}_{name}", label_visibility="collapsed",
                                on_change=self._set_quantity, args=(basket_id, name))
                c3.button("", icon=":material/delete:", key=f"del_{basket_id}_{name}",
                          help=f"Remove {name}", type="tertiary",
                          on_click=self._remove_item, args=(basket_id, name))
            units = sum(line["quantity"] for line in items)
            st.markdown(f"**{len(items)} items · {units} units**")
        self._suggestions(basket_id, [line["item_name"] for line in items])
        with st.form(f"add_{basket_id}", clear_on_submit=True, border=True):
            st.markdown("**Add an item**")
            c1, c2 = st.columns([3, 1])
            name = c1.selectbox("Item", self.app.graph.items(), index=None,
                                accept_new_options=True, placeholder="Search or type a new item",
                                label_visibility="collapsed")
            quantity = c2.number_input("Qty", min_value=1, value=1, step=1,
                                       label_visibility="collapsed")
            if st.form_submit_button("Add to basket", icon=":material/add:", width="stretch"):
                self._add_item(basket_id, name, int(quantity))
        if st.button("Delete basket", icon=":material/delete_forever:", width="stretch"):
            self._delete_dialog(basket_id)

    def _suggestions(self, basket_id: int, names: list[str]) -> None:
        # "often bought with this basket": best confidence partners of its items
        graph, best = self.app.graph, {}  # item -> (confidence, from item)
        for name in names:
            if name not in graph.items():
                continue
            for a in graph.recommend(name, 5, "confidence", self.app.reliable_min_count):
                if a.other not in names and a.confidence > best.get(a.other, (0, ""))[0]:
                    best[a.other] = (a.confidence, name)
        top = sorted(best.items(), key=lambda kv: -kv[1][0])[:4]
        if not top:
            return
        st.caption(":material/lightbulb: Often bought with this basket")
        cells = [cell for _ in range(0, len(top), 2) for cell in st.columns(2)]
        for column, (name, (confidence, source)) in zip(cells, top, strict=False):
            column.button(f"+ {name}", key=f"sug_{basket_id}_{name}", width="stretch",
                          help=f"{confidence:.0%} of baskets with {source} also had {name}",
                          on_click=self._quick_add, args=(basket_id, name))

    def _quick_add(self, basket_id: int, name: str) -> None:
        self.app.repository.add_item(basket_id, name, 1)
        self._done("add_item", f"Added {name} to basket #{basket_id}.",
                   basket=basket_id, item=name, quantity=1)

    def _set_quantity(self, basket_id: int, name: str) -> None:
        quantity = st.session_state[f"qty_{basket_id}_{name}"]
        try:
            self.app.repository.update_quantity(basket_id, name, quantity)
            self._done("update_quantity", f"{name}: quantity set to {quantity}.",
                       basket=basket_id, item=name, quantity=quantity)
        except BasketAppError as exc:
            st.session_state["flash"] = str(exc)

    def _remove_item(self, basket_id: int, name: str) -> None:
        self.app.repository.remove_item(basket_id, name)
        self._done("remove_item", f"Removed {name} from basket #{basket_id}.",
                   basket=basket_id, item=name)

    def _add_item(self, basket_id: int, name: str | None, quantity: int) -> None:
        if not name:
            st.warning("Choose or type an item first.")
            return
        self.app.repository.add_item(basket_id, name, quantity)
        self._done("add_item", f"Added {quantity} × {name} to basket #{basket_id}.",
                   basket=basket_id, item=name, quantity=quantity)
        st.rerun()

    @st.dialog("New basket", icon=":material/add_shopping_cart:")
    def _new_basket_dialog(self) -> None:
        member = st.number_input("Member number", min_value=1, step=1, value=1000)
        day = st.date_input("Date", value=self.app.analytics.available_range()["last_date"],
                            min_value=date(2000, 1, 1),
                            max_value=datetime.now().astimezone().date())
        first_item = st.selectbox("First item (optional)", self.app.graph.items(), index=None,
                                  accept_new_options=True, placeholder="Search or type an item")
        if st.button("Create basket", type="primary", width="stretch"):
            basket_id = self.app.repository.add_basket(int(member), day)
            if first_item:
                self.app.repository.add_item(basket_id, first_item)
            st.session_state["basket_id"] = basket_id
            self._done("add_basket", f"Basket #{basket_id} ready for member {member}.",
                       basket=basket_id, member=int(member))
            st.rerun()

    @st.dialog("Delete basket?", icon=":material/warning:")
    def _delete_dialog(self, basket_id: int) -> None:
        st.write(f"Basket **#{basket_id}** and all its items will be removed. "
                 "This can't be undone.")
        c1, c2 = st.columns(2)
        if c1.button("Cancel", width="stretch"):
            st.rerun()
        if c2.button("Delete", type="primary", icon=":material/delete_forever:",
                     width="stretch"):
            self.app.repository.delete_basket(basket_id)
            st.session_state.pop("basket_id", None)
            self._done("delete_basket", f"Deleted basket #{basket_id}.", basket=basket_id)
            st.rerun()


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
