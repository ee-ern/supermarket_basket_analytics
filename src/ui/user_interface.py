"""Interactive terminal interface (menu-driven), built with the `rich` library.

The UI only handles input, validation messages and display. Every action is
delegated to BasketApp's components, so no analysis or SQL lives here.
"""

from __future__ import annotations

import webbrowser
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.algorithms.cooccurrence_graph import METRICS
from src.app import BasketApp
from src.core.exceptions import BasketAppError
from src.db.basket_repository import EXAMPLE_QUERIES
from src.services.basket_analytics import BasketFilter


class BackToMenu(Exception):
    """Raised when the user types 'b' at any prompt to leave the current screen."""


class UserInterface:
    """Menu loop. input_func and console can be replaced in tests."""

    def __init__(self, app: BasketApp, console: Console | None = None,
                 input_func: Callable[[str], str] | None = None) -> None:
        self.app = app
        self.console = console or Console()
        self._input = input_func or self.console.input
        self.menu: dict[str, tuple[str, Callable[[], None]]] = {
            "1": ("Load / refresh data from CSV", self.load_data),
            "2": ("Dataset overview", self.show_overview),
            "3": ("View cleaned records", self.view_records),
            "4": ("Search & filter (multi-criteria)", self.search_and_filter),
            "5": ("Manage baskets (add / update / delete)", self.manage_baskets),
            "6": ("Item & member insights", self.insights),
            "7": ("Trends & basket sizes", self.trends),
            "8": ("Recommendations (co-occurrence graph)", self.recommendations),
            "9": ("Run SQL queries", self.sql_queries),
            "10": ("Create charts", self.create_charts),
            "11": ("Export reports", self.export_reports),
            "0": ("Exit", self._exit),
        }
        self._running = True

    # ================================================================ loop
    def run(self) -> None:
        self.console.print(Panel.fit(
            "[bold]Supermarket Basket Analytics[/bold]\n"
            "Data management, SQL and AI-ready basket insights",
            border_style="blue"))
        if not self.app.has_data():
            self.console.print("[yellow]The database is empty.[/yellow]")
            if self._confirm("Load the dataset from config.yaml now?", default=True):
                self._run_action(self.load_data_default)
        while self._running:
            self._show_menu()
            try:
                choice = self._ask("Choose an option").lower()
            except BackToMenu:                       # already at the main menu
                continue
            except (EOFError, KeyboardInterrupt):
                break
            if choice not in self.menu:
                self._error(f"'{choice}' is not an option. Type a number from the menu.")
                continue
            label, action = self.menu[choice]
            self.app.logger.log_action("menu", option=label)
            self._run_action(action)
        self.console.print("[blue]Goodbye.[/blue]")

    def _run_action(self, action: Callable[[], None]) -> None:
        """Run one screen; expected errors are shown, never crash the app."""
        try:
            action()
        except BackToMenu:
            self.console.print("[dim]Back to the main menu.[/dim]")
        except BasketAppError as exc:
            self._error(str(exc))
            self.app.logger.warning(f"User-facing error: {exc}")
        except (EOFError, KeyboardInterrupt):
            self._running = False

    def _show_menu(self) -> None:
        counts = self.app.repository.summary_counts()
        status = (f"{counts['baskets']:,} baskets · {counts['members']:,} members · "
                  f"{counts['items']:,} items" if counts["baskets"] else "no data loaded")
        self.console.rule("[bold]Main menu[/bold]", align="left", style="blue")
        self.console.print(f"[dim]Database: {status}[/dim]")
        table = Table(box=None, show_header=False, padding=(0, 1))
        table.add_column(style="bold cyan", justify="right")
        table.add_column()
        for key, (label, _) in self.menu.items():
            table.add_row(key, label)
        self.console.print(table)

    def _exit(self) -> None:
        self._running = False

    # ======================================================== input helpers
    def _ask(self, prompt: str, default: str | None = None) -> str:
        hint = f" [dim]({default})[/dim]" if default not in (None, "") else ""
        answer = self._input(f"[bold]{prompt}[/bold]{hint}: ").strip()
        if answer.lower() == "b":
            raise BackToMenu
        return answer or (default or "")

    def _ask_optional(self, prompt: str) -> str | None:
        answer = self._ask(f"{prompt} [dim](Enter to skip)[/dim]")
        return answer or None

    def _ask_int(self, prompt: str, default: int | None = None, minimum: int = 1,
                 maximum: int | None = None, optional: bool = False) -> int | None:
        label = f"{prompt} [dim](Enter to skip)[/dim]" if optional else prompt
        while True:
            text = self._ask(label, None if default is None else str(default))
            if not text and optional:
                return None
            try:
                value = int(text)
            except ValueError:
                self._error(f"'{text}' is not a whole number.")
                continue
            if value < minimum:
                self._error(f"Enter a number of at least {minimum}.")
            elif maximum is not None and value > maximum:
                self._error(f"Enter a number no larger than {maximum}.")
            else:
                return value

    def _ask_date(self, prompt: str, optional: bool = False) -> date | None:
        while True:
            text = self._ask(f"{prompt} (YYYY-MM-DD)" + (" [dim](Enter to skip)[/dim]"
                                                         if optional else ""))
            if not text and optional:
                return None
            try:
                return datetime.strptime(text, "%Y-%m-%d").date()
            except ValueError:
                self._error(f"'{text}' is not a valid date. Example: 2015-03-21")

    def _ask_item(self, prompt: str = "Item name") -> str:
        while True:
            text = self._ask(prompt)
            if text:
                return text
            self._error("Please type an item name.")

    def _confirm(self, prompt: str, default: bool = False) -> bool:
        answer = self._ask(f"{prompt} (y/n)", "y" if default else "n").lower()
        return answer in ("y", "yes")

    def _choose(self, title: str, options: dict[str, str]) -> str:
        """Small numbered sub-menu; returns the chosen key."""
        self.console.print(f"\n[bold]{title}[/bold]")
        for key, label in options.items():
            self.console.print(f"  [bold cyan]{key:>2}[/bold cyan]  {label}")
        while True:
            choice = self._ask("Choose", "b")
            if choice in options:
                return choice
            self._error("Not an option. Type a number, or b to go back.")

    # ======================================================= output helpers
    def _error(self, message: str) -> None:
        self.console.print(f"[bold red]✖[/bold red] {message}")

    def _success(self, message: str) -> None:
        self.console.print(f"[bold green]✔[/bold green] {message}")

    def _table(self, data: pd.DataFrame | list[dict[str, Any]], title: str,
               max_rows: int = 25) -> None:
        frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
        if frame.empty:
            self.console.print(f"[yellow]{title}: no rows.[/yellow]")
            return
        self.console.print(f"\n[bold]{title}[/bold]")     # own line: never wraps
        table = Table(box=box.SIMPLE_HEAVY, header_style="bold blue")
        for column in frame.columns:
            numeric = pd.api.types.is_numeric_dtype(frame[column])
            table.add_column(str(column).replace("_", " "),
                             justify="right" if numeric else "left")
        identifiers = [self._is_identifier(column) for column in frame.columns]
        for row in frame.head(max_rows).itertuples(index=False):
            table.add_row(*[str(value) if is_id else self._format(value)
                            for value, is_id in zip(row, identifiers, strict=True)])
        self.console.print(table)
        if len(frame) > max_rows:
            self.console.print(f"[dim]Showing {max_rows} of {len(frame):,} rows.[/dim]")

    @staticmethod
    def _is_identifier(column: object) -> bool:
        """Member numbers, basket ids and years are labels, so no thousands separator."""
        name = str(column).lower()
        return name.endswith("id") or name in ("member", "year")

    @staticmethod
    def _format(value: Any) -> str:
        if isinstance(value, pd.Timestamp | datetime):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, float):
            return f"{value:,.4f}".rstrip("0").rstrip(".")
        if isinstance(value, int) and not isinstance(value, bool):
            return f"{value:,}"
        return str(value)

    def _key_values(self, values: dict[str, Any], title: str) -> None:
        self.console.print(f"\n[bold]{title}[/bold]")
        table = Table(box=box.SIMPLE, show_header=False)
        table.add_column(style="cyan")
        table.add_column(justify="right")
        for key, value in values.items():
            table.add_row(str(key).replace("_", " "), self._format(value))
        self.console.print(table)

    def _require_data(self) -> None:
        if not self.app.has_data():
            raise BasketAppError("No data loaded yet. Choose option 1 first.")

    # ============================================================ 1. load
    def load_data_default(self) -> None:
        self._load(None)

    def load_data(self) -> None:
        default = self.app.config.path("raw_data")
        self.console.print("Any CSV with the columns set in config.yaml "
                           f"({', '.join(self.app.config.required_columns)}) can be loaded.")
        text = self._ask("CSV file to load", str(default))
        if self.app.has_data() and not self._confirm(
                "This replaces all data in the database. Continue?", default=True):
            return
        self._load(Path(text).expanduser())

    def _load(self, path: Path | None) -> None:
        with self.console.status("Loading, cleaning and storing the data..."):
            result = self.app.load_dataset(path)
        self._key_values(dict(result.report.summary_rows()), "Cleaning report")
        self._success(f"Database ready: {self.app.repository.summary_counts()['baskets']:,} "
                      "baskets stored.")

    # ======================================================== 2. overview
    def show_overview(self) -> None:
        self._require_data()
        self._key_values(self.app.analytics.overview(), "Dataset overview")
        coverage = self.app.analytics.available_range()
        self.console.print(f"[dim]Years in the data: "
                           f"{', '.join(map(str, coverage['years']))}[/dim]")
        self._key_values(self.app.graph.summary(), "Co-occurrence graph")

    # ========================================================= 3. records
    def view_records(self) -> None:
        self._require_data()
        lines = self.app.analytics.lines
        page_size = self._ask_int("Rows per page", default=self.app.top_k * 2, maximum=500)
        start = 0
        while start < len(lines):
            end = min(start + page_size, len(lines))
            self._table(lines.iloc[start:end], f"Basket lines {start + 1:,}-{end:,} of "
                        f"{len(lines):,}", max_rows=page_size)
            if end >= len(lines) or self._ask("Enter = next page, q = stop").lower() == "q":
                break
            start = end

    # ========================================================== 4. filter
    def _ask_filter(self) -> BasketFilter:
        coverage = self.app.analytics.available_range()
        self.console.print(
            f"[dim]Data covers {coverage['first_date']} to {coverage['last_date']} "
            f"(years: {', '.join(map(str, coverage['years']))}). "
            "Press Enter to skip any criterion; filters combine with AND.[/dim]")
        return BasketFilter(
            member_id=self._ask_int("Member number", optional=True),
            item=self._ask_optional("Item name contains"),
            date_from=self._ask_date("From date", optional=True),
            date_to=self._ask_date("To date", optional=True),
            year=self._ask_int("Year", optional=True),
            month=self._ask_int("Month (1-12)", optional=True, maximum=12),
            min_size=self._ask_int("Minimum basket size (items)", optional=True),
            max_size=self._ask_int("Maximum basket size (items)", optional=True),
        )

    def search_and_filter(self) -> None:
        self._require_data()
        criteria = self._ask_filter()
        result = self.app.analytics.filter(criteria)
        self.app.logger.log_action("filter", criteria=criteria.describe(), rows=len(result))
        self._key_values(self.app.analytics.filter_summary(criteria),
                         f"Matches for: {criteria.describe()}")
        self._table(result, "Matching basket lines", max_rows=self.app.top_k * 2)
        if not result.empty and self._confirm("Export these rows to CSV?"):
            path = self.app.exporter.export_csv(result, "filtered_basket_lines")
            self.app.logger.log_action("export_csv", path=str(path), rows=len(result))
            self._success(f"Saved {path}")

    # ============================================================ 5. CRUD
    def manage_baskets(self) -> None:
        repo = self.app.repository
        options = {"1": "View a basket", "2": "View a member's baskets",
                   "3": "Add a new basket", "4": "Add an item to a basket",
                   "5": "Change an item's quantity", "6": "Change a basket's date",
                   "7": "Remove an item from a basket", "8": "Delete a basket",
                   "b": "Back"}
        while True:
            choice = self._choose("Manage baskets", options)
            if choice == "b":
                return
            try:
                if choice == "1":
                    self._show_basket(self._ask_int("Basket id"))
                elif choice == "2":
                    member = self._ask_int("Member number")
                    rows = [dict(r) for r in repo.get_member_baskets(member)]
                    self._table(rows, f"Baskets of member {member}")
                elif choice == "3":
                    basket_id = repo.add_basket(self._ask_int("Member number"),
                                                self._ask_date("Purchase date"))
                    self._success(f"Created basket {basket_id}. Add items with option 4.")
                    self.app.logger.log_action("add_basket", basket_id=basket_id)
                elif choice == "4":
                    basket_id = self._ask_int("Basket id")
                    item = self._ask_item()
                    qty = repo.add_item(basket_id, item, self._ask_int("Quantity", default=1))
                    self._success(f"Basket {basket_id}: quantity of '{item}' is now {qty}.")
                    self.app.logger.log_action("add_item", basket_id=basket_id, item=item)
                    self._show_basket(basket_id)
                elif choice == "5":
                    basket_id = self._ask_int("Basket id")
                    item = self._ask_item()
                    repo.update_quantity(basket_id, item, self._ask_int("New quantity"))
                    self._success("Quantity updated.")
                    self.app.logger.log_action("update_quantity", basket_id=basket_id, item=item)
                    self._show_basket(basket_id)
                elif choice == "6":
                    basket_id = self._ask_int("Basket id")
                    repo.update_basket_date(basket_id, self._ask_date("New date"))
                    self._success("Date updated.")
                    self.app.logger.log_action("update_basket_date", basket_id=basket_id)
                elif choice == "7":
                    basket_id = self._ask_int("Basket id")
                    item = self._ask_item()
                    repo.remove_item(basket_id, item)
                    self._success(f"Removed '{item}'.")
                    self.app.logger.log_action("remove_item", basket_id=basket_id, item=item)
                elif choice == "8":
                    basket_id = self._ask_int("Basket id")
                    self._show_basket(basket_id)
                    if self._confirm(f"Delete basket {basket_id} and all its items?"):
                        repo.delete_basket(basket_id)
                        self._success(f"Deleted basket {basket_id}.")
                        self.app.logger.log_action("delete_basket", basket_id=basket_id)
            except BasketAppError as exc:          # stay in this sub-menu after an error
                self._error(str(exc))

    def _show_basket(self, basket_id: int | None) -> None:
        basket = self.app.repository.get_basket(basket_id) if basket_id else None
        if basket is None:
            raise BasketAppError(f"Basket {basket_id} does not exist.")
        self.console.print(f"[bold]Basket {basket['basket_id']}[/bold] · member "
                           f"{basket['member_id']} · {basket['purchase_date']}")
        self._table(basket["items"], "Items")

    # ======================================================== 6. insights
    def insights(self) -> None:
        self._require_data()
        a = self.app.analytics
        options = {"1": "Most purchased items", "2": "Least purchased items",
                   "3": "Most active members", "4": "Purchases per member (spread)",
                   "5": "Common item pairs", "6": "Customers who bought X also bought...",
                   "b": "Back"}
        while (choice := self._choose("Item & member insights", options)) != "b":
            try:
                n = None if choice in ("4", "6") else self._ask_int(
                    "How many results", default=self.app.top_k)
                if choice == "1":
                    self._table(a.top_items(n), f"Top {n} items")
                elif choice == "2":
                    self._table(a.bottom_items(n), f"Bottom {n} items")
                elif choice == "3":
                    self._table(a.most_active_members(n), f"Top {n} members")
                elif choice == "4":
                    self._key_values(a.member_purchase_summary(), "Baskets per member")
                elif choice == "5":
                    self._table(a.common_pairs(n), f"Top {n} item pairs (SQL self-join)")
                elif choice == "6":
                    item = self._ask_item()
                    self._table(a.also_bought(item, self.app.top_k),
                                f"Bought with '{item}' (by confidence)")
            except BasketAppError as exc:
                self._error(str(exc))

    # ========================================================== 7. trends
    def trends(self) -> None:
        self._require_data()
        a = self.app.analytics
        options = {"1": "Monthly activity", "2": "Day-of-week activity",
                   "3": "Busiest days", "4": "Basket size distribution", "b": "Back"}
        while (choice := self._choose("Trends & basket sizes", options)) != "b":
            if choice == "1":
                self._table(a.monthly_activity(), "Monthly activity", max_rows=120)
            elif choice == "2":
                self._table(a.weekday_activity(), "Baskets by day of the week")
            elif choice == "3":
                daily = a.daily_activity().sort_values("baskets", ascending=False)
                self._table(daily, "Busiest days", max_rows=self.app.top_k)
            elif choice == "4":
                self._table(a.basket_size_distribution(), "Basket sizes")
                self._key_values(a.basket_size_stats(), "Basket size statistics")

    # ================================================= 8. recommendations
    def recommendations(self) -> None:
        self._require_data()
        graph = self.app.graph
        options = {"1": "Recommend items for an item (top-k heap)",
                   "2": "Strongest pairs in the whole store",
                   "3": "Most connected items (centrality)",
                   "4": "Items related within N steps (BFS)",
                   "5": "How the measures work", "b": "Back"}
        while (choice := self._choose("Recommendations", options)) != "b":
            try:
                if choice in ("1", "2"):
                    metric = self._ask(f"Rank by ({'/'.join(METRICS)})", "lift").lower()
                    if metric not in METRICS:
                        raise BasketAppError(f"Choose one of: {', '.join(METRICS)}.")
                    k = self._ask_int("How many results", default=self.app.top_k)
                    min_count = self._ask_int("Minimum baskets together",
                                              default=self.app.min_pair_count)
                    if choice == "1":
                        item = self._ask_item()
                        result = graph.recommend(item, k, metric, min_count)
                        title = f"Customers who bought '{item}' also bought (by {metric})"
                    else:
                        result = graph.strongest_pairs(k, metric, min_count)
                        title = f"Strongest item pairs (by {metric})"
                    self._table(graph.to_frame(result), title)
                    self.app.logger.log_action("recommend", metric=metric, k=k)
                elif choice == "3":
                    k = self._ask_int("How many results", default=self.app.top_k)
                    self._table(graph.centrality(k), "Most connected items")
                elif choice == "4":
                    item = self._ask_item()
                    hops = self._ask_int("Maximum steps", default=2, maximum=5)
                    min_count = self._ask_int("Only follow pairs seen in at least N baskets",
                                              default=self.app.min_pair_count)
                    related = graph.related_within(item, hops, min_count)
                    self._table([{"item": k, "steps": v} for k, v in related.items()],
                                f"Items within {hops} steps of '{item}'",
                                max_rows=self.app.top_k * 3)
                elif choice == "5":
                    self.console.print(Panel(
                        "[bold]support[/bold]  = baskets with both / all baskets\n"
                        "[bold]confidence[/bold] = baskets with both / baskets with the item\n"
                        "[bold]lift[/bold] = confidence / (share of baskets with the other item)"
                        "\n\nlift > 1: bought together more often than chance; "
                        "lift < 1: less often.\nRanking by lift stops very popular items "
                        "appearing in every list.", title="Association measures",
                        border_style="blue"))
            except BasketAppError as exc:
                self._error(str(exc))

    # ============================================================== 9. SQL
    def sql_queries(self) -> None:
        self._require_data()
        names = list(EXAMPLE_QUERIES)
        options = {str(i): name for i, name in enumerate(names, start=1)}
        options["c"] = "Type my own query (read-only)"
        options["b"] = "Back"
        while (choice := self._choose("SQL queries", options)) != "b":
            try:
                if choice == "c":
                    sql = self._ask("SQL")
                else:
                    sql = EXAMPLE_QUERIES[names[int(choice) - 1]]
                    self.console.print(Panel(sql.strip(), title="SQL", border_style="dim"))
                rows = self.app.repository.run_read_only_query(sql)
                self._table([dict(r) for r in rows], "Result", max_rows=50)
                self.app.logger.log_action("sql_query", rows=len(rows))
            except BasketAppError as exc:
                self._error(str(exc))

    # =========================================================== 10. charts
    def create_charts(self) -> None:
        self._require_data()
        with self.console.status("Drawing charts..."):
            paths = self.app.charts.create_all(self.app.analytics, self.app.graph,
                                               n=self.app.top_k)
        for path in paths:
            self._success(str(path))
        self.app.logger.log_action("create_charts", count=len(paths))
        if self._confirm("Open the charts now?", default=True):
            for path in paths:
                webbrowser.open(path.resolve().as_uri())

    # =========================================================== 11. export
    def export_reports(self) -> None:
        self._require_data()
        options = {"1": "Full analytics report (Excel, one sheet per analysis)",
                   "2": "Filtered basket lines (CSV)", "3": "All cleaned records (CSV)",
                   "b": "Back"}
        while (choice := self._choose("Export", options)) != "b":
            try:
                if choice == "1":
                    path = self.app.exporter.export_full_report(
                        self.app.analytics, self.app.graph, self.app.top_k,
                        self.app.min_pair_count, self.app.last_cleaning)
                elif choice == "2":
                    criteria = self._ask_filter()
                    path = self.app.exporter.export_csv(self.app.analytics.filter(criteria),
                                                        "filtered_basket_lines")
                else:
                    path = self.app.exporter.export_csv(self.app.analytics.lines,
                                                        "all_basket_lines")
                self.app.logger.log_action("export", path=str(path))
                self._success(f"Saved {path}")
            except BasketAppError as exc:
                self._error(str(exc))
