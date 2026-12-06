"""Tests for the ranking strategies (abstract base class + polymorphism)."""

import pytest

from src.algorithms.cooccurrence_graph import Association
from src.algorithms.ranking import (
    RANKINGS,
    ConfidenceRanking,
    CountRanking,
    LiftRanking,
    RankingStrategy,
    get_ranking,
)
from src.core.exceptions import DataValidationError

# One association with different values for every measure.
SAMPLE = Association(item="bread", other="butter", together=4, support=0.04,
                     confidence=0.25, lift=1.8)


def test_base_class_cannot_be_created() -> None:
    with pytest.raises(TypeError):
        RankingStrategy()                      # abstract: score() has no body


@pytest.mark.parametrize("strategy, expected", [
    (LiftRanking(), 1.8), (ConfidenceRanking(), 0.25), (CountRanking(), 4.0)])
def test_each_strategy_scores_differently(strategy, expected) -> None:
    """Same method call, different behaviour: polymorphism."""
    assert strategy.score(SAMPLE) == expected


@pytest.mark.parametrize("strategy, text", [
    (LiftRanking(), "1.8× as likely as average to also buy butter"),
    (ConfidenceRanking(), "25.0% of baskets containing bread also contained butter"),
    (CountRanking(), "bread and butter were bought together in 4 baskets")])
def test_each_strategy_explains_itself(strategy, text) -> None:
    assert text in strategy.explain(SAMPLE)


def test_registry_holds_every_strategy() -> None:
    assert list(RANKINGS) == ["lift", "confidence", "count"]
    assert all(isinstance(s, RankingStrategy) for s in RANKINGS.values())
    assert all(s.description for s in RANKINGS.values())


def test_get_ranking_by_name_or_object() -> None:
    assert isinstance(get_ranking(" LIFT "), LiftRanking)
    strategy = CountRanking()
    assert get_ranking(strategy) is strategy


def test_get_ranking_rejects_unknown_name() -> None:
    with pytest.raises(DataValidationError, match="Ranking must be one of"):
        get_ranking("magic")


def test_sort_key_breaks_ties_alphabetically() -> None:
    a = Association("x", "apple", 1, 0.1, 0.5, 1.0)
    b = Association("x", "banana", 1, 0.1, 0.5, 1.0)
    assert LiftRanking().sort_key(a) > LiftRanking().sort_key(b)   # apple ranks first


def test_new_strategy_plugs_into_the_graph(sample_csv_path) -> None:
    """Open/closed: a new rule works without changing the graph."""
    import pandas as pd

    from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph

    class FewestBasketsFirst(RankingStrategy):
        name = "rarest"
        description = "Least common pairs first (for testing)."

        def score(self, association: Association) -> float:
            return -association.together

        def explain(self, association: Association) -> str:
            return "rare pair"

    lines = pd.DataFrame({"basket_id": [1, 1, 2, 2, 3, 3],
                          "item_name": ["a", "b", "a", "b", "a", "c"]})
    graph = ItemCooccurrenceGraph.from_lines(lines)
    assert [x.other for x in graph.recommend("a", ranking=FewestBasketsFirst())] == ["c", "b"]
