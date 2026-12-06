"""The application's screens: a main menu and one short method per action.

Every screen only asks (through ConsoleIO), calls a component of BasketApp,
and shows the result. No SQL, analysis or file handling lives here.
Sub-menus are tables of {key: (label, method)}, so there are no long
if/elif chains: adding an action means adding one line and one method.
"""

from __future__ import annotations

import webbrowser
from collections.abc import Callable

from src.algorithms.ranking import RANKINGS
from src.app import BasketApp
from src.core.exceptions import BasketAppError
from src.db.basket_repository import EXAMPLE_QUERIES
from src.services.basket_analytics import BasketFilter
from src.ui.console_io import BackToMenu, ConsoleIO

Action = Callable[[], None]


class UserInterface:
    """Menu-driven terminal interface for BasketApp."""

    def __init__(self, app: BasketApp, io: ConsoleIO | None = None) -> None:
        self.app = app
        self.io = io or ConsoleIO()
        self._running = True
        self.menu: dict[str, tuple[str, Action]] = {
            "1": ("Load / refresh data from CSV", self.load_data),
            "2": ("Dataset overview", self.show_overview),
            "3": ("View & search records (SQL)", self.view_records),
            "4": ("Filter & analyse (multi-criteria)", self.filter_baskets),
            "5": ("Manage baskets (add / update / delete)", self.manage_baskets),
            "6": ("Item & member insights", self.insights),
            "7": ("Trends & basket sizes", self.trends),
            "8": ("Recommendations (co-occurrence graph)", self.recommendations),
            "9": ("Run SQL queries", self.sql_queries),
            "10": ("Create charts", self.create_charts),
            "11": ("Export reports", self.export_reports),
            "0": ("Exit", self.stop),
        }

    # ================================================================== loop
    def run(self) -> None:
        self.io.panel("[bold]Supermarket Basket Analytics[/bold]\n"
                      "Data management, SQL and AI-ready basket insights", title="Welcome")
        if not self.app.has_data():
            self.io.note("The database is empty.")
            if self.io.confirm("Load the dataset from config.yaml now?", default=True):
                self._run(lambda: self._load(None))
        while self._running:
            self._show_menu()
            try:
                choice = self.io.ask("Choose an option").lower()
            except BackToMenu:
                continue                                    # already at the main menu
            except (EOFError, KeyboardInterrupt):
                break
            if choice in self.menu:
                label, action = self.menu[choice]
                self.app.logger.log_action("menu", option=label)
                self._run(action)
            else:
                self.io.error(f"'{choice}' is not an option. Type a number from the menu.")
        self.io.note("Goodbye.")

    def stop(self) -> None:
        self._running = False

    def _run(self, action: Action) -> None:
        """Run one screen; expected errors are shown and never crash the app."""
        try:
            action()
        except BackToMenu:
            self.io.note("Back to the main menu.")
        except BasketAppError as exc:
            self.io.error(str(exc))
            self.app.logger.warning(f"User-facing error: {exc}")
        except (EOFError, KeyboardInterrupt):
            self.stop()

    def _show_menu(self) -> None:
        counts = self.app.repository.summary_counts()
        status = (f"{counts['baskets']:,} baskets · {counts['members']:,} members · "
                  f"{counts['items']:,} items" if counts["baskets"] else "no data loaded")
        self.io.console.rule("[bold]Main menu[/bold]", align="left", style="blue")
        self.io.note(f"Database: {status}")
        for key, (label, _) in self.menu.items():
            self.io.console.print(f" [bold cyan]{key:>2}[/bold cyan]  {label}")

    def _submenu(self, title: str, actions: dict[str, tuple[str, Action]]) -> None:
        """Repeat: choose an action, run it; errors keep the user in this sub-menu."""
        options = {key: label for key, (label, _) in actions.items()}
        while (choice := self.io.choose(title, options)) != "b":
            try:
                actions[choice][1]()
            except BasketAppError as exc:
                self.io.error(str(exc))

    def _require_data(self) -> None:
        if not self.app.has_data():
            raise BasketAppError("No data loaded yet. Choose option 1 first.")

    # ================================================================ 1 load
    def load_data(self) -> None:
        columns = ", ".join(self.app.config.required_columns)
        self.io.note(f"Any CSV with the columns {columns} can be loaded (set in config.yaml).")
        path = self.io.ask("CSV file to load", str(self.app.config.path("raw_data")))
        if self.app.has_data() and not self.io.confirm(
                "This replaces all data in the database. Continue?", default=True):
            return
        self._load(path)

    def _load(self, path: str | None) -> None:
        with self.io.status("Loading, cleaning and storing the data..."):
            result = self.app.load_dataset(path)
        self.io.key_values(dict(result.report.summary_rows()), "Cleaning report")
        self.io.success(f"Database ready: {result.report.baskets:,} baskets stored.")

    # ============================================================ 2 overview
    def show_overview(self) -> None:
        self._require_data()
        self.io.key_values(self.app.analytics.overview(), "Dataset overview")
        years = self.app.analytics.available_range()["years"]
        self.io.note(f"Years in the data: {', '.join(map(str, years))}")
        self.io.key_values(self.app.graph.summary(), "Co-occurrence graph")

    # ============================================================= 3 records
    def view_records(self) -> None:
        """SQL search in the repository (member, item, date range), shown page by page."""
        self._require_data()
        self.io.note("Search with SQL. Press Enter to skip a field and see everything.")
        rows = self.app.repository.search(
            member_id=self.io.ask_int("Member number", optional=True),
            item=self.io.ask_text("Item name contains", optional=True),
            date_from=self.io.ask_date("From date", optional=True),
            date_to=self.io.ask_date("To date", optional=True))
        self.app.logger.log_action("search_records", rows=len(rows))
        self._page([dict(row) for row in rows], "Basket lines")

    def _page(self, rows: list[dict], title: str) -> None:
        if not rows:
            self.io.note("No matching records.")
            return
        size = self.io.ask_int("Rows per page", default=self.app.top_k * 2, maximum=500)
        for start in range(0, len(rows), size):
            end = min(start + size, len(rows))
            self.io.table(rows[start:end], f"{title} {start + 1:,}-{end:,} of {len(rows):,}",
                          max_rows=size)
            if end < len(rows) and self.io.ask("Enter = next page, q = stop").lower() == "q":
                return

    # ============================================================== 4 filter
    def ask_filter(self) -> BasketFilter:
        coverage = self.app.analytics.available_range()
        self.io.note(f"Data covers {coverage['first_date']} to {coverage['last_date']}. "
                     "Press Enter to skip a criterion; criteria combine with AND.")
        return BasketFilter(
            member_id=self.io.ask_int("Member number", optional=True),
            item=self.io.ask_text("Item name contains", optional=True),
            date_from=self.io.ask_date("From date", optional=True),
            date_to=self.io.ask_date("To date", optional=True),
            year=self.io.ask_int("Year", optional=True),
            month=self.io.ask_int("Month (1-12)", optional=True, maximum=12),
            min_size=self.io.ask_int("Minimum basket size (items)", optional=True),
            max_size=self.io.ask_int("Maximum basket size (items)", optional=True))

    def filter_baskets(self) -> None:
        self._require_data()
        criteria = self.ask_filter()
        result = self.app.analytics.filter(criteria)
        self.app.logger.log_action("filter", criteria=criteria.describe(), rows=len(result))
        self.io.key_values(self.app.analytics.filter_summary(criteria),
                           f"Matches for: {criteria.describe()}")
        self.io.table(result, "Matching basket lines", max_rows=self.app.top_k * 2)
        if not result.empty and self.io.confirm("Export these rows to CSV?"):
            self._saved(self.app.exporter.export_csv(result, "filtered_basket_lines"))

    # ================================================================ 5 CRUD
    def manage_baskets(self) -> None:
        self._submenu("Manage baskets", {
            "1": ("View a basket", lambda: self._show_basket(self.io.ask_int("Basket id"))),
            "2": ("View a member's baskets", self._member_baskets),
            "3": ("Add a new basket", self._add_basket),
            "4": ("Add an item to a basket", self._add_item),
            "5": ("Change an item's quantity", self._update_quantity),
            "6": ("Change a basket's date", self._update_date),
            "7": ("Remove an item from a basket", self._remove_item),
            "8": ("Delete a basket", self._delete_basket),
        })

    def _show_basket(self, basket_id: int) -> None:
        basket = self.app.repository.get_basket(basket_id)
        if basket is None:
            raise BasketAppError(f"Basket {basket_id} does not exist.")
        self.io.heading(f"Basket {basket['basket_id']} · member {basket['member_id']} · "
                        f"{basket['purchase_date']}")
        self.io.table(basket["items"], "Items")

    def _member_baskets(self) -> None:
        member = self.io.ask_int("Member number")
        rows = [dict(row) for row in self.app.repository.get_member_baskets(member)]
        self.io.table(rows, f"Baskets of member {member}")

    def _add_basket(self) -> None:
        basket_id = self.app.repository.add_basket(self.io.ask_int("Member number"),
                                                   self.io.ask_date("Purchase date"))
        self._changed("add_basket", f"Created basket {basket_id}. Add items with option 4.",
                      basket_id=basket_id)

    def _add_item(self) -> None:
        basket_id, item = self.io.ask_int("Basket id"), self.io.ask_text("Item name")
        quantity = self.app.repository.add_item(basket_id, item,
                                                self.io.ask_int("Quantity", default=1))
        self._changed("add_item", f"Basket {basket_id}: quantity of '{item}' is now {quantity}.",
                      basket_id=basket_id, item=item)
        self._show_basket(basket_id)

    def _update_quantity(self) -> None:
        basket_id, item = self.io.ask_int("Basket id"), self.io.ask_text("Item name")
        self.app.repository.update_quantity(basket_id, item, self.io.ask_int("New quantity"))
        self._changed("update_quantity", "Quantity updated.", basket_id=basket_id, item=item)
        self._show_basket(basket_id)

    def _update_date(self) -> None:
        basket_id = self.io.ask_int("Basket id")
        self.app.repository.update_basket_date(basket_id, self.io.ask_date("New date"))
        self._changed("update_basket_date", "Date updated.", basket_id=basket_id)

    def _remove_item(self) -> None:
        basket_id, item = self.io.ask_int("Basket id"), self.io.ask_text("Item name")
        self.app.repository.remove_item(basket_id, item)
        self._changed("remove_item", f"Removed '{item}'.", basket_id=basket_id, item=item)

    def _delete_basket(self) -> None:
        basket_id = self.io.ask_int("Basket id")
        self._show_basket(basket_id)
        if self.io.confirm(f"Delete basket {basket_id} and all its items?"):
            self.app.repository.delete_basket(basket_id)
            self._changed("delete_basket", f"Deleted basket {basket_id}.", basket_id=basket_id)

    def _changed(self, action: str, message: str, **details: object) -> None:
        """Confirm and log a change made by the user."""
        self.io.success(message)
        self.app.logger.log_action(action, **details)

    # ============================================================ 6 insights
    def insights(self) -> None:
        self._require_data()
        a = self.app.analytics
        self._submenu("Item & member insights", {
            "1": ("Most purchased items", lambda: self._ranked(a.top_items, "Top {n} items")),
            "2": ("Least purchased items",
                  lambda: self._ranked(a.bottom_items, "Bottom {n} items")),
            "3": ("Most active members",
                  lambda: self._ranked(a.most_active_members, "Top {n} members")),
            "4": ("Purchases per member (spread)",
                  lambda: self.io.key_values(a.member_purchase_summary(), "Baskets per member")),
            "5": ("Common item pairs (SQL)",
                  lambda: self._ranked(a.common_pairs, "Top {n} item pairs")),
            "6": ("Customers who bought X also bought...", self._also_bought),
        })

    def _ranked(self, method: Callable[[int], object], title: str) -> None:
        n = self.io.ask_int("How many results", default=self.app.top_k)
        self.io.table(method(n), title.format(n=n))

    def _also_bought(self) -> None:
        item = self.io.ask_text("Item name")
        self.io.table(self.app.analytics.also_bought(item),
                      f"Bought with '{item}' (by confidence)")

    # ============================================================== 7 trends
    def trends(self) -> None:
        self._require_data()
        a = self.app.analytics
        self._submenu("Trends & basket sizes", {
            "1": ("Monthly activity",
                  lambda: self.io.table(a.monthly_activity(), "Monthly activity", max_rows=120)),
            "2": ("Day-of-week activity",
                  lambda: self.io.table(a.weekday_activity(), "Baskets by day of the week")),
            "3": ("Busiest days", lambda: self.io.table(
                a.daily_activity().sort_values("baskets", ascending=False), "Busiest days",
                max_rows=self.app.top_k)),
            "4": ("Basket size distribution", self._basket_sizes),
        })

    def _basket_sizes(self) -> None:
        self.io.table(self.app.analytics.basket_size_distribution(), "Basket sizes")
        self.io.key_values(self.app.analytics.basket_size_stats(), "Basket size statistics")

    # ===================================================== 8 recommendations
    def recommendations(self) -> None:
        self._require_data()
        self._submenu("Recommendations", {
            "1": ("Recommend items for an item (top-k heap)", self._recommend),
            "2": ("Strongest pairs in the whole store", self._strongest_pairs),
            "3": ("Most connected items (centrality)", self._centrality),
            "4": ("Items related within N steps (BFS)", self._related),
            "5": ("How the ranking rules work", self._explain_rankings),
        })

    def _ask_ranking(self) -> tuple[str, int, int]:
        ranking = self.io.ask(f"Rank by ({' / '.join(RANKINGS)})", next(iter(RANKINGS)))
        k = self.io.ask_int("How many results", default=self.app.top_k)
        min_count = self.io.ask_int("Minimum baskets together", default=self.app.min_pair_count)
        return ranking, k, min_count

    def _recommend(self) -> None:
        ranking, k, min_count = self._ask_ranking()
        item = self.io.ask_text("Item name")
        graph = self.app.graph
        result = graph.recommend(item, k, ranking, min_count)
        self.io.table(graph.to_frame(result), f"Bought with '{item}' (by {ranking})")
        self.app.logger.log_action("recommend", item=item, ranking=ranking, k=k)

    def _strongest_pairs(self) -> None:
        ranking, k, min_count = self._ask_ranking()
        graph = self.app.graph
        self.io.table(graph.to_frame(graph.strongest_pairs(k, ranking, min_count)),
                      f"Strongest item pairs (by {ranking})")

    def _centrality(self) -> None:
        k = self.io.ask_int("How many results", default=self.app.top_k)
        self.io.table(self.app.graph.centrality(k), "Most connected items")

    def _related(self) -> None:
        item = self.io.ask_text("Item name")
        hops = self.io.ask_int("Maximum steps", default=2, maximum=5)
        min_count = self.io.ask_int("Only follow pairs seen in at least N baskets",
                                    default=self.app.min_pair_count)
        related = self.app.graph.related_within(item, hops, min_count)
        self.io.table([{"item": name, "steps": steps} for name, steps in related.items()],
                      f"Items within {hops} steps of '{item}'", max_rows=self.app.top_k * 3)

    def _explain_rankings(self) -> None:
        # Each strategy describes itself: the UI needs no knowledge of the formulas.
        text = "\n".join(f"[bold]{name}[/bold]: {strategy.description}"
                         for name, strategy in RANKINGS.items())
        self.io.panel(text, title="Ranking rules")

    # ================================================================= 9 SQL
    def sql_queries(self) -> None:
        self._require_data()
        actions: dict[str, tuple[str, Action]] = {
            str(number): (name, lambda sql=sql: self._run_sql(sql, show=True))
            for number, (name, sql) in enumerate(EXAMPLE_QUERIES.items(), start=1)}
        actions["c"] = ("Type my own query (read-only)",
                        lambda: self._run_sql(self.io.ask_text("SQL")))
        self._submenu("SQL queries", actions)

    def _run_sql(self, sql: str, show: bool = False) -> None:
        if show:
            self.io.panel(sql.strip(), title="SQL")
        rows = self.app.repository.run_read_only_query(sql)
        self.io.table([dict(row) for row in rows], "Result", max_rows=50)
        self.app.logger.log_action("sql_query", rows=len(rows))

    # ============================================================= 10 charts
    def create_charts(self) -> None:
        self._require_data()
        with self.io.status("Drawing charts..."):
            paths = self.app.charts.create_all(self.app.analytics, self.app.graph,
                                               n=self.app.top_k)
        for path in paths:
            self.io.success(str(path))
        self.app.logger.log_action("create_charts", count=len(paths))
        if self.io.confirm("Open the charts now?", default=True):
            for path in paths:
                webbrowser.open(path.resolve().as_uri())

    # ============================================================= 11 export
    def export_reports(self) -> None:
        self._require_data()
        app = self.app
        self._submenu("Export", {
            "1": ("Full analytics report (Excel, one sheet per analysis)",
                  lambda: self._saved(app.exporter.export_full_report(
                      app.analytics, app.graph, app.top_k, app.min_pair_count,
                      app.last_cleaning))),
            "2": ("Filtered basket lines (CSV)",
                  lambda: self._saved(app.exporter.export_csv(
                      app.analytics.filter(self.ask_filter()), "filtered_basket_lines"))),
            "3": ("All cleaned records (CSV)",
                  lambda: self._saved(app.exporter.export_csv(app.analytics.lines,
                                                              "all_basket_lines"))),
        })

    def _saved(self, path: object) -> None:
        self.io.success(f"Saved {path}")
        self.app.logger.log_action("export", path=str(path))
