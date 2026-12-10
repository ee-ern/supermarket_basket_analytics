"""Ways to rank recommendations: by lift, confidence or count."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from src.core.exceptions import DataValidationError

if TYPE_CHECKING:
    from src.algorithms.cooccurrence_graph import Association


class RankingStrategy(ABC):
    """Base class. Higher score ranks first."""

    name: str = ""
    description: str = ""

    @abstractmethod
    def score(self, association: Association) -> float: ...

    @abstractmethod
    def explain(self, association: Association) -> str:
        """Short sentence for the dashboard."""

    def sort_key(self, association: Association) -> tuple[float, int, tuple[int, ...]]:
        """Score, then baskets together, then A-Z."""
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


RANKINGS: dict[str, RankingStrategy] = {
    strategy.name: strategy for strategy in (LiftRanking(), ConfidenceRanking(), CountRanking())
}


def alphabetical_first(text: str) -> tuple[int, ...]:
    """So nlargest puts 'apple' before 'banana' on ties."""
    return tuple(-ord(ch) for ch in text)


def get_ranking(ranking: str | RankingStrategy) -> RankingStrategy:
    """Strategy object or its name."""
    if isinstance(ranking, RankingStrategy):
        return ranking
    try:
        return RANKINGS[str(ranking).strip().lower()]
    except KeyError as exc:
        raise DataValidationError(
            f"Ranking must be one of {list(RANKINGS)}, got '{ranking}'.") from exc
