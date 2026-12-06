"""Terminal input and output: prompts with validation, tables and messages.

Keeping this separate from the screens (user_interface.py) means each class
has one job: ConsoleIO knows *how* to ask and show; UserInterface knows
*what* to ask and show. Tests replace input_func with scripted answers.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date, datetime
from typing import Any

import pandas as pd
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

BACK = "b"          # typing this at any prompt returns to the previous menu


class BackToMenu(Exception):
    """Raised when the user types 'b' to leave the current screen."""


class ConsoleIO:
    """Asks questions (re-asking until the answer is valid) and displays results."""

    def __init__(self, console: Console | None = None,
                 input_func: Callable[[str], str] | None = None) -> None:
        self.console = console or Console()
        self._input = input_func or self.console.input

    # ================================================================ asking
    def ask(self, prompt: str, default: str | None = None) -> str:
        """Free text. Enter gives the default; 'b' goes back."""
        hint = f" [dim]({default})[/dim]" if default else ""
        answer = self._input(f"[bold]{prompt}[/bold]{hint}: ").strip()
        if answer.lower() == BACK:
            raise BackToMenu
        return answer or (default or "")

    def ask_text(self, prompt: str, optional: bool = False) -> str | None:
        """Non-empty text (or None when optional and skipped)."""
        while True:
            answer = self.ask(self._label(prompt, optional))
            if answer or optional:
                return answer or None
            self.error("Please type something.")

    def ask_int(self, prompt: str, default: int | None = None, minimum: int = 1,
                maximum: int | None = None, optional: bool = False) -> int | None:
        """Whole number within [minimum, maximum], re-asked until valid."""
        while True:
            text = self.ask(self._label(prompt, optional),
                            None if default is None else str(default))
            if not text and optional:
                return None
            problem = self._int_problem(text, minimum, maximum)
            if problem is None:
                return int(text)
            self.error(problem)

    def ask_date(self, prompt: str, optional: bool = False) -> date | None:
        """Date typed as YYYY-MM-DD, re-asked until valid."""
        while True:
            text = self.ask(self._label(f"{prompt} (YYYY-MM-DD)", optional))
            if not text and optional:
                return None
            try:
                return datetime.strptime(text, "%Y-%m-%d").date()
            except ValueError:
                self.error(f"'{text}' is not a valid date. Example: 2015-03-21")

    def confirm(self, prompt: str, default: bool = False) -> bool:
        return self.ask(f"{prompt} (y/n)", "y" if default else "n").lower() in ("y", "yes")

    def choose(self, title: str, options: dict[str, str]) -> str:
        """Numbered list of options; returns the chosen key ('b' = back)."""
        self.heading(title)
        for key, label in options.items():
            self.console.print(f"  [bold cyan]{key:>2}[/bold cyan]  {label}")
        self.console.print(f"  [bold cyan]{BACK:>2}[/bold cyan]  Back")
        while True:
            choice = self.ask("Choose", BACK).lower()   # Enter = back (no exception)
            if choice == BACK or choice in options:
                return choice
            self.error(f"'{choice}' is not an option.")

    @staticmethod
    def _label(prompt: str, optional: bool) -> str:
        return f"{prompt} [dim](Enter to skip)[/dim]" if optional else prompt

    @staticmethod
    def _int_problem(text: str, minimum: int, maximum: int | None) -> str | None:
        try:
            value = int(text)
        except ValueError:
            return f"'{text}' is not a whole number."
        if value < minimum:
            return f"Enter a number of at least {minimum}."
        if maximum is not None and value > maximum:
            return f"Enter a number no larger than {maximum}."
        return None

    # =============================================================== showing
    def heading(self, text: str) -> None:
        self.console.print(f"\n[bold]{text}[/bold]")     # own line, so it never wraps

    def error(self, message: str) -> None:
        self.console.print(f"[bold red]✖[/bold red] {message}")

    def success(self, message: str) -> None:
        self.console.print(f"[bold green]✔[/bold green] {message}")

    def note(self, message: str) -> None:
        self.console.print(f"[dim]{message}[/dim]")

    def panel(self, text: str, title: str) -> None:
        self.console.print(Panel(text, title=title, border_style="blue"))

    def status(self, message: str) -> AbstractContextManager:
        """Spinner while a slow step runs: `with io.status("Loading..."):`."""
        return self.console.status(message)

    def table(self, data: pd.DataFrame | list[dict[str, Any]], title: str,
              max_rows: int = 25) -> None:
        frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
        if frame.empty:
            self.console.print(f"[yellow]{title}: no rows.[/yellow]")
            return
        self.heading(title)
        table = Table(box=box.SIMPLE_HEAVY, header_style="bold blue")
        for column in frame.columns:
            numeric = pd.api.types.is_numeric_dtype(frame[column])
            table.add_column(str(column).replace("_", " "),
                             justify="right" if numeric else "left")
        identifiers = [self._is_identifier(column) for column in frame.columns]
        for row in frame.head(max_rows).itertuples(index=False):
            table.add_row(*[str(value) if is_id else self.format(value)
                            for value, is_id in zip(row, identifiers, strict=True)])
        self.console.print(table)
        if len(frame) > max_rows:
            self.note(f"Showing {max_rows} of {len(frame):,} rows.")

    def key_values(self, values: dict[str, Any], title: str) -> None:
        self.heading(title)
        table = Table(box=box.SIMPLE, show_header=False)
        table.add_column(style="cyan")
        table.add_column(justify="right")
        for key, value in values.items():
            table.add_row(str(key).replace("_", " "), self.format(value))
        self.console.print(table)

    @staticmethod
    def _is_identifier(column: object) -> bool:
        """Member numbers, basket ids and years are labels: no thousands separator."""
        name = str(column).lower()
        return name.endswith("id") or name in ("member", "year")

    @staticmethod
    def format(value: Any) -> str:
        if isinstance(value, pd.Timestamp | datetime):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, float):
            return f"{value:,.4f}".rstrip("0").rstrip(".")
        if isinstance(value, int) and not isinstance(value, bool):
            return f"{value:,}"
        return str(value)
