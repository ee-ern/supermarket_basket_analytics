"""Item co-occurrence graph: the project's main data structure and algorithms.

Representation
--------------
A weighted, undirected graph stored as an adjacency map:

    adjacency = {"whole milk": {"rolls/buns": 209, "soda": 174, ...}, ...}

    node   = an item
    edge   = two items bought in the same basket at least once
    weight = number of baskets containing both items

Each edge is stored in both directions (A -> B and B -> A), so all of an
item's partners are found with one dictionary lookup.
item_baskets[x] holds how many baskets contain x, which the association
measures below need.

Association measures for an edge X -> Y (N = number of baskets)
---------------------------------------------------------------
    support(X, Y)       = baskets(X and Y) / N
    confidence(X -> Y)  = baskets(X and Y) / baskets(X)
    lift(X -> Y)        = confidence(X -> Y) / (baskets(Y) / N)

lift > 1 means Y appears with X more often than its overall popularity
predicts; lift < 1 means less often. Ranking by lift stops very popular items
from appearing in every recommendation list.

Complexity (V = items, E = edges, d = neighbours of an item, k = results,
b_i = distinct items in basket i)
---------------------------------------------------------------------------
    build                O(sum of b_i^2) time, O(V + E) space
    neighbours / weight  O(1) to reach the neighbours, O(d) to list them
    recommend (top-k)    O(d log k) with a heap (heapq.nlargest)
    strongest_pairs      O(E log k)
    centrality           O(V + E) to score, O(V log k) to pick the top k
    related_within (BFS) O(V + E)
"""

from __future__ import annotations

import heapq
from collections import Counter, deque
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

import pandas as pd

from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError
from src.data.data_cleaner import DataCleaner

if TYPE_CHECKING:
    import networkx as nx

logger = ActivityLogger.get_logger("ItemCooccurrenceGraph")

METRICS = ("lift", "confidence", "count")


@dataclass(frozen=True)
class Association:
    """One scored edge X -> Y."""

    item: str            # X, the item the user asked about
    other: str           # Y, the recommended / related item
    together: int        # baskets containing both
    support: float
    confidence: float
    lift: float

    def as_dict(self) -> dict[str, object]:
        return {"item": self.item, "also_bought": self.other, "baskets_together": self.together,
                "support": round(self.support, 4), "confidence": round(self.confidence, 4),
                "lift": round(self.lift, 3)}


class ItemCooccurrenceGraph:
    """Weighted item co-occurrence graph built from basket lines."""

    def __init__(self) -> None:
        self._adjacency: dict[str, dict[str, int]] = {}
        self._item_baskets: Counter[str] = Counter()
        self.basket_count = 0

    # ================================================================== build
    @classmethod
    def from_lines(cls, lines: pd.DataFrame) -> ItemCooccurrenceGraph:
        """Build from a DataFrame with 'basket_id' and 'item_name' columns."""
        missing = {"basket_id", "item_name"} - set(lines.columns)
        if missing:
            raise DataValidationError(f"Cannot build graph: missing columns {sorted(missing)}")
        baskets = lines.groupby("basket_id")["item_name"].apply(lambda s: set(s))
        graph = cls()
        graph.build(baskets.tolist())
        return graph

    def build(self, baskets: Iterable[Iterable[str]]) -> None:
        """Add every basket: +1 to each item and to each pair of items in it.

        Time O(sum of b_i^2): a basket of b items has b(b-1)/2 pairs.
        Items are de-duplicated per basket, so quantity does not inflate weights.
        """
        for basket in baskets:
            items = sorted(set(basket))
            if not items:
                continue
            self.basket_count += 1
            for item in items:
                self._item_baskets[item] += 1
                self._adjacency.setdefault(item, {})
            for a, b in combinations(items, 2):
                self._adjacency[a][b] = self._adjacency[a].get(b, 0) + 1
                self._adjacency[b][a] = self._adjacency[b].get(a, 0) + 1
        logger.info("Graph built: %s items, %s edges from %s baskets",
                    self.node_count, self.edge_count, self.basket_count)

    # ================================================================ basics
    @property
    def node_count(self) -> int:
        return len(self._adjacency)

    @property
    def edge_count(self) -> int:
        return sum(len(neighbours) for neighbours in self._adjacency.values()) // 2

    def density(self) -> float:
        """Share of all possible item pairs that were ever bought together."""
        v = self.node_count
        return 0.0 if v < 2 else self.edge_count / (v * (v - 1) / 2)

    def items(self) -> list[str]:
        return sorted(self._adjacency)

    def _key(self, item: str) -> str:
        name = DataCleaner.standardise_item_name(item)
        if name not in self._adjacency:
            raise DataValidationError(f"'{name}' is not in the data.")
        return name

    def __contains__(self, item: str) -> bool:
        return DataCleaner.standardise_item_name(item) in self._adjacency

    def baskets_with(self, item: str) -> int:
        return self._item_baskets[self._key(item)]

    def neighbours(self, item: str) -> dict[str, int]:
        """Items bought with `item` and how many baskets they shared. O(1) lookup."""
        return dict(self._adjacency[self._key(item)])

    def weight(self, a: str, b: str) -> int:
        return self._adjacency[self._key(a)].get(self._key(b), 0)

    # ============================================================ measures
    def association(self, item: str, other: str) -> Association:
        x, y = self._key(item), self._key(other)
        together = self._adjacency[x].get(y, 0)
        n = self.basket_count
        support = together / n
        confidence = together / self._item_baskets[x]
        lift = confidence / (self._item_baskets[y] / n)
        return Association(x, y, together, support, confidence, lift)

    def _score(self, association: Association, metric: str) -> float:
        if metric == "lift":
            return association.lift
        if metric == "confidence":
            return association.confidence
        return float(association.together)

    @staticmethod
    def _check(metric: str, k: int, min_count: int) -> None:
        if metric not in METRICS:
            raise DataValidationError(f"Metric must be one of {list(METRICS)}, got '{metric}'.")
        for label, value in (("k", k), ("min_count", min_count)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise DataValidationError(f"{label} must be a whole number >= 1, got {value!r}.")

    # ===================================================== top-k with a heap
    def recommend(self, item: str, k: int = 10, metric: str = "lift",
                  min_count: int = 1) -> list[Association]:
        """'Customers who bought X also bought ...', best k by the chosen metric.

        heapq.nlargest keeps only the best k candidates in a heap while scanning
        the d neighbours: O(d log k), cheaper than sorting all d (O(d log d)).
        min_count drops pairs seen in too few baskets, where lift is unreliable.
        Ties are broken by baskets together, then alphabetically.
        """
        self._check(metric, k, min_count)
        x = self._key(item)
        candidates = (self.association(x, y) for y, w in self._adjacency[x].items()
                      if w >= min_count)
        return heapq.nlargest(k, candidates,
                              key=lambda a: (self._score(a, metric), a.together,
                                             _reverse_alpha(a.other)))

    def strongest_pairs(self, k: int = 10, metric: str = "count",
                        min_count: int = 1) -> list[Association]:
        """Best k item pairs in the whole graph. O(E log k) with a heap."""
        self._check(metric, k, min_count)
        candidates = (self.association(a, b)
                      for a, neighbours in self._adjacency.items()
                      for b, w in neighbours.items() if a < b and w >= min_count)
        return heapq.nlargest(k, candidates,
                              key=lambda s: (self._score(s, metric), s.together,
                                             _reverse_alpha(s.item + "|" + s.other)))

    # =========================================================== centrality
    def centrality(self, k: int = 10) -> list[dict[str, object]]:
        """Most connected items.

        degree   = number of different items it was bought with
        degree_centrality = degree / (V - 1), the share of all other items
        strength = sum of edge weights (total co-purchases)
        Ranked by degree, then strength. O(V + E) to score, O(V log k) to pick.
        """
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise DataValidationError(f"k must be a whole number >= 1, got {k!r}.")
        others = max(self.node_count - 1, 1)
        scored = ((len(nb), sum(nb.values()), item) for item, nb in self._adjacency.items())
        best = heapq.nlargest(k, scored, key=lambda t: (t[0], t[1], _reverse_alpha(t[2])))
        return [{"item_name": item, "degree": degree,
                 "degree_centrality": round(degree / others, 4), "strength": strength,
                 "baskets": self._item_baskets[item]}
                for degree, strength, item in best]

    # ================================================================== BFS
    def related_within(self, item: str, max_hops: int = 2,
                       min_count: int = 1) -> dict[str, int]:
        """Breadth-first search: items reachable within max_hops, with their distance.

        Only edges seen in at least min_count baskets are followed, so the
        result shows items linked through genuinely repeated co-purchases.
        Hop 1 = bought directly with the item; hop 2 = bought with one of those.
        O(V + E).
        """
        if isinstance(max_hops, bool) or not isinstance(max_hops, int) or max_hops < 1:
            raise DataValidationError(f"max_hops must be a whole number >= 1, got {max_hops!r}.")
        start = self._key(item)
        distance = {start: 0}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            if distance[current] == max_hops:
                continue
            for neighbour, w in self._adjacency[current].items():
                if w >= min_count and neighbour not in distance:
                    distance[neighbour] = distance[current] + 1
                    queue.append(neighbour)
        del distance[start]
        return dict(sorted(distance.items(), key=lambda kv: (kv[1], kv[0])))

    # ============================================================== exports
    def summary(self) -> dict[str, float]:
        return {"items (nodes)": self.node_count, "pairs (edges)": self.edge_count,
                "baskets": self.basket_count, "density": round(self.density(), 4)}

    def to_frame(self, associations: list[Association]) -> pd.DataFrame:
        return pd.DataFrame([a.as_dict() for a in associations],
                            columns=["item", "also_bought", "baskets_together",
                                     "support", "confidence", "lift"])

    def to_networkx(self, top_items: int | None = None, min_count: int = 1) -> nx.Graph:
        """networkx copy for drawing (and for checking this class in tests).

        top_items keeps only the most frequently bought items, so a chart of
        a large dataset stays readable.
        """
        import networkx as nx  # only needed for drawing

        keep = set(self._adjacency)
        if top_items is not None:
            keep = {item for item, _ in self._item_baskets.most_common(top_items)}
        graph = nx.Graph()
        for item in keep:
            graph.add_node(item, baskets=self._item_baskets[item])
        for a in keep:
            for b, w in self._adjacency[a].items():
                if b in keep and a < b and w >= min_count:
                    graph.add_edge(a, b, weight=w)
        return graph


def _reverse_alpha(text: str) -> tuple[int, ...]:
    """Sort key that puts 'apple' above 'banana' inside heapq.nlargest."""
    return tuple(-ord(ch) for ch in text)
