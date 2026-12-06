"""How recommendations are ranked: one class per ranking rule (Strategy pattern).

RankingStrategy is an abstract base class: it defines the method every rule
must provide, score(), but not how. Each subclass gives its own score().
The graph calls strategy.score(association) without knowing which rule it was
given - that is polymorphism. A new rule (e.g. "conviction") is one new class
added to RANKINGS; the graph and the UI do not change (open/closed principle).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.algorithms.cooccurrence_graph import Association


class RankingStrategy(ABC):
    """A rule for scoring an X -> Y association; higher scores rank first."""

    name: str = ""
    description: str = ""

    @abstractmethod
    def score(self, association: Association) -> float:
        """Return this rule's score for the association."""

    @abstractmethod
    def explain(self, association: Association) -> str:
        """One plain-English sentence describing the association under this rule."""

    def sort_key(self, association: Association) -> tuple[float, int, tuple[int, ...]]:
        """Score first; ties broken by baskets together, then alphabetically (A before Z)."""
        return (self.score(association), association.together,
                alphabetical_first(f"{association.item}|{association.other}"))

    def __str__(self) -> str:
        return self.name


class LiftRanking(RankingStrategy):
    name = "lift"
    description = ("confidence / share of baskets with the other item. Above 1: bought "
                   "together more often than chance. Corrects for very popular items.")

    def score(self, association: Association) -> float:
        return association.lift

    def explain(self, association: Association) -> str:
        a = association
        return (f"Customers who bought {a.item} were {a.lift:.1f}× as likely as average "
                f"to also buy {a.other} (together in {a.together:,} baskets).")


class ConfidenceRanking(RankingStrategy):
    name = "confidence"
    description = "Share of baskets with the item that also contain the other item."

    def score(self, association: Association) -> float:
        return association.confidence

    def explain(self, association: Association) -> str:
        a = association
        return (f"{a.confidence:.1%} of baskets containing {a.item} also contained "
                f"{a.other} ({a.together:,} baskets).")


class CountRanking(RankingStrategy):
    name = "count"
    description = "Number of baskets containing both items (raw popularity of the pair)."

    def score(self, association: Association) -> float:
        return float(association.together)

    def explain(self, association: Association) -> str:
        a = association
        return f"{a.item} and {a.other} were bought together in {a.together:,} baskets."


# Every available rule, by name. Order = order shown in the menu.
RANKINGS: dict[str, RankingStrategy] = {
    strategy.name: strategy for strategy in (LiftRanking(), ConfidenceRanking(), CountRanking())
}


def alphabetical_first(text: str) -> tuple[int, ...]:
    """Key that makes heapq.nlargest put 'apple' before 'banana' when scores tie."""
    return tuple(-ord(ch) for ch in text)


def get_ranking(ranking: str | RankingStrategy) -> RankingStrategy:
    """Accept a strategy object or its name ('lift', 'confidence', 'count')."""
    if isinstance(ranking, RankingStrategy):
        return ranking
    try:
        return RANKINGS[str(ranking).strip().lower()]
    except KeyError as exc:
        raise DataValidationError(
            f"Ranking must be one of {list(RANKINGS)}, got '{ranking}'.") from exc
