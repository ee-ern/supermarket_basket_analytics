"""Tests for ItemCooccurrenceGraph.

Hand-worked values for the 6 sample baskets (N = 6):
  baskets per item: whole milk 5, rolls/buns 2, yogurt 2, the other four 1 each
  edges (weight):   whole milk-rolls/buns 2, and weight 1 for
                    whole milk-yogurt, whole milk-cream cheese, cream cheese-rolls/buns,
                    soda-yogurt, whole milk-tropical fruit, whole milk-uht-milk
  lift(rolls/buns -> cream cheese) = (1/2) / (1/6) = 3.0
  lift(rolls/buns -> whole milk)   = (2/2) / (5/6) = 1.2
"""

from pathlib import Path

import networkx as nx
import pandas as pd
import pytest

from src.algorithms.cooccurrence_graph import ItemCooccurrenceGraph
from src.core.exceptions import DataValidationError
from src.data.data_loader import DataLoader
from src.db.basket_repository import BasketRepository
from src.db.database_manager import DatabaseManager
from tests.helpers import REQUIRED, make_cleaner


@pytest.fixture
def repo(sample_csv_path: Path):
    cleaned = make_cleaner().clean(DataLoader(sample_csv_path, REQUIRED).load()).data
    db = DatabaseManager(":memory:")
    db.initialise_schema()
    repository = BasketRepository(db)
    repository.load_cleaned_data(cleaned)
    yield repository
    db.close()


@pytest.fixture
def graph(repo) -> ItemCooccurrenceGraph:
    return ItemCooccurrenceGraph.from_lines(repo.lines_frame())


# ============================================================= structure
def test_counts_and_density(graph) -> None:
    assert (graph.node_count, graph.edge_count, graph.basket_count) == (7, 7, 6)
    assert graph.density() == pytest.approx(7 / 21)


def test_edges_are_stored_both_ways(graph) -> None:
    assert graph.weight("whole milk", "rolls/buns") == graph.weight("rolls/buns", "whole milk") == 2
    assert graph.weight("soda", "uht-milk") == 0


def test_neighbours_and_lookup_cleans_names(graph) -> None:
    assert graph.neighbours("  Yogurt ") == {"whole milk": 1, "soda": 1}


def test_quantity_does_not_inflate_weights(graph) -> None:
    # Basket B1 holds whole milk x2, but the pair is still counted once for it.
    assert graph.baskets_with("whole milk") == 5


def test_edge_weights_match_sql_self_join(repo, graph) -> None:
    for row in repo.item_pairs():
        assert graph.weight(row["item_a"], row["item_b"]) == row["baskets"]
    assert len(repo.item_pairs()) == graph.edge_count


def test_matches_networkx(graph) -> None:
    g = graph.to_networkx()
    assert (g.number_of_nodes(), g.number_of_edges()) == (graph.node_count, graph.edge_count)
    assert nx.density(g) == pytest.approx(graph.density())
    assert g.degree("whole milk", weight="weight") == 6       # strength: 2+1+1+1+1


# =============================================================== measures
def test_association_measures(graph) -> None:
    a = graph.association("rolls/buns", "cream cheese")
    assert (a.together, a.support, a.confidence, a.lift) == (1, pytest.approx(1 / 6), 0.5,
                                                             pytest.approx(3.0))
    b = graph.association("rolls/buns", "whole milk")
    assert b.confidence == 1.0 and b.lift == pytest.approx(1.2)


def test_recommend_by_lift_demotes_popular_item(graph) -> None:
    by_lift = [a.other for a in graph.recommend("rolls/buns", ranking="lift")]
    by_count = [a.other for a in graph.recommend("rolls/buns", ranking="count")]
    assert by_lift == ["cream cheese", "whole milk"]
    assert by_count == ["whole milk", "cream cheese"]


def test_recommend_tie_break_and_k(graph) -> None:
    top = graph.recommend("whole milk", k=3, ranking="lift")
    # lift 1.2 for rolls/buns, cream cheese, tropical fruit, uht-milk; rolls/buns has 2 baskets.
    assert [a.other for a in top] == ["rolls/buns", "cream cheese", "tropical fruit"]


def test_recommend_min_count(graph) -> None:
    assert [a.other for a in graph.recommend("whole milk", min_count=2)] == ["rolls/buns"]


def test_recommend_matches_sorting_everything(graph) -> None:
    """The heap must give the same answer as a full sort, just faster."""
    heap = graph.recommend("whole milk", k=5, ranking="confidence")
    every = sorted((graph.association("whole milk", y) for y in graph.neighbours("whole milk")),
                   key=lambda a: (-a.confidence, -a.together, a.other))[:5]
    assert [a.other for a in heap] == [a.other for a in every]


def test_strongest_pairs(graph) -> None:
    top = graph.strongest_pairs(1)[0]
    assert {top.item, top.other} == {"rolls/buns", "whole milk"} and top.together == 2


@pytest.mark.parametrize("kwargs", [{"ranking": "magic"}, {"k": 0}, {"min_count": 0},
                                    {"k": "3"}])
def test_recommend_rejects_bad_arguments(graph, kwargs) -> None:
    with pytest.raises(DataValidationError):
        graph.recommend("whole milk", **kwargs)


def test_unknown_item_rejected(graph) -> None:
    with pytest.raises(DataValidationError, match="not in the data"):
        graph.recommend("caviar")


def test_unknown_item_suggests_close_matches(graph) -> None:
    with pytest.raises(DataValidationError, match="Did you mean: whole milk"):
        graph.recommend("whole milkk")


# ============================================================ centrality
def test_centrality(graph) -> None:
    top = graph.centrality(2)
    assert top[0] == {"item_name": "whole milk", "degree": 5, "degree_centrality": 0.8333,
                      "strength": 6, "baskets": 5}
    assert top[1]["item_name"] == "rolls/buns"           # degree 2, strength 3


def test_centrality_matches_networkx(graph) -> None:
    expected = nx.degree_centrality(graph.to_networkx())
    for row in graph.centrality(graph.node_count):
        assert row["degree_centrality"] == pytest.approx(expected[row["item_name"]], abs=1e-4)


# ==================================================================== BFS
def test_bfs_two_hops(graph) -> None:
    assert graph.related_within("soda", max_hops=2) == {"yogurt": 1, "whole milk": 2}


def test_bfs_three_hops_reaches_more(graph) -> None:
    result = graph.related_within("soda", max_hops=3)
    assert result["rolls/buns"] == 3 and len(result) == 6


def test_bfs_respects_min_count(graph) -> None:
    assert graph.related_within("whole milk", max_hops=3, min_count=2) == {"rolls/buns": 1}


def test_bfs_matches_networkx_shortest_paths(graph) -> None:
    expected = nx.single_source_shortest_path_length(graph.to_networkx(), "soda", cutoff=3)
    expected.pop("soda")
    assert graph.related_within("soda", max_hops=3) == dict(
        sorted(expected.items(), key=lambda kv: (kv[1], kv[0])))


# ================================================================ other
def test_build_from_plain_lists() -> None:
    graph = ItemCooccurrenceGraph()
    graph.build([["a", "b", "c"], ["a", "b"], [], ["c"]])
    assert graph.basket_count == 3                         # the empty basket is skipped
    assert graph.weight("a", "b") == 2 and graph.weight("a", "c") == 1


def test_from_lines_needs_columns() -> None:
    with pytest.raises(DataValidationError, match="missing columns"):
        ItemCooccurrenceGraph.from_lines(pd.DataFrame({"x": [1]}))


def test_to_frame_and_summary(graph) -> None:
    frame = graph.to_frame(graph.recommend("yogurt"))
    assert list(frame.columns) == ["item", "also_bought", "baskets_together",
                                   "support", "confidence", "lift"]
    assert graph.summary()["pairs (edges)"] == 7


def test_to_networkx_top_items(graph) -> None:
    assert graph.to_networkx(top_items=3).number_of_nodes() == 3
