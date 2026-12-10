"""Item co-occurrence graph used for recommendations.

Items are nodes; an edge's weight is the number of baskets containing both items.
Stored as an adjacency map: {"whole milk": {"rolls/buns": 209, ...}, ...}

support(X, Y)    = baskets with X and Y / all baskets
confidence(X->Y) = baskets with X and Y / baskets with X
lift(X->Y)       = confidence(X->Y) / share of baskets with Y

Complexity: build O(sum of b^2) for baskets of b items, recommend O(d log k),
strongest_pairs O(E log k), centrality and BFS O(V + E).
"""

from __future__ import annotations

import heapq
from collections import Counter, deque
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import get_close_matches
from itertools import combinations
from typing import TYPE_CHECKING

import pandas as pd

from src.algorithms.ranking import RankingStrategy, alphabetical_first, get_ranking
from src.core.activity_logger import ActivityLogger
from src.core.exceptions import DataValidationError
from src.data.data_cleaner import DataCleaner

if TYPE_CHECKING:
    import networkx as nx

logger = ActivityLogger.get_logger("ItemCooccurrenceGraph")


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
        """Count each item, and each pair of items, once per basket."""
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
        """The stored name for an item, or a helpful error with close matches."""
        name = DataCleaner.standardise_item_name(item)
        if name not in self._adjacency:
            close = get_close_matches(name, self._adjacency, n=3, cutoff=0.6)
            hint = f" Did you mean: {', '.join(close)}?" if close else ""
            raise DataValidationError(f"'{name}' is not in the data.{hint}")
        return name

    def baskets_with(self, item: str) -> int:
        return self._item_baskets[self._key(item)]

    def neighbours(self, item: str) -> dict[str, int]:
        """Items bought with `item` and how many baskets they shared. O(1) lookup."""
        return dict(self._adjacency[self._key(item)])

    def weight(self, a: str, b: str) -> int:
        return self._adjacency[self._key(a)].get(self._key(b), 0)

    def association(self, item: str, other: str) -> Association:
        x, y = self._key(item), self._key(other)
        together = self.weight(x, y)
        n = self.basket_count
        support = together / n
        confidence = together / self._item_baskets[x]
        lift = confidence / (self._item_baskets[y] / n)
        return Association(x, y, together, support, confidence, lift)

    def recommend(self, item: str, k: int = 10, ranking: str | RankingStrategy = "lift",
                  min_count: int = 1) -> list[Association]:
        """Top k items bought with `item`, ranked by the given strategy.

        heapq.nlargest keeps only the best k, so this is O(d log k) for d neighbours.
        """
        strategy = get_ranking(ranking)
        _require_whole_number(k, "k")
        _require_whole_number(min_count, "min_count")
        x = self._key(item)
        candidates = (self.association(x, y) for y, w in self._adjacency[x].items()
                      if w >= min_count)
        return heapq.nlargest(k, candidates, key=strategy.sort_key)

    def strongest_pairs(self, k: int = 10, ranking: str | RankingStrategy = "count",
                        min_count: int = 1) -> list[Association]:
        """Best k item pairs in the whole graph. O(E log k) with a heap."""
        strategy = get_ranking(ranking)
        _require_whole_number(k, "k")
        _require_whole_number(min_count, "min_count")
        candidates = (self.association(a, b)
                      for a, neighbours in self._adjacency.items()
                      for b, w in neighbours.items() if a < b and w >= min_count)
        return heapq.nlargest(k, candidates, key=strategy.sort_key)

    def centrality(self, k: int = 10) -> list[dict[str, object]]:
        """Items bought with the most different items (degree), then by total weight."""
        _require_whole_number(k, "k")
        others = max(self.node_count - 1, 1)
        scored = ((len(nb), sum(nb.values()), item) for item, nb in self._adjacency.items())
        best = heapq.nlargest(k, scored, key=lambda t: (t[0], t[1], alphabetical_first(t[2])))
        return [{"item_name": item, "degree": degree,
                 "degree_centrality": round(degree / others, 4), "strength": strength,
                 "baskets": self._item_baskets[item]}
                for degree, strength, item in best]

    def related_within(self, item: str, max_hops: int = 2,
                       min_count: int = 1) -> dict[str, int]:
        """Breadth-first search: items within max_hops of `item`, with their distance."""
        _require_whole_number(max_hops, "max_hops")
        _require_whole_number(min_count, "min_count")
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

    def summary(self) -> dict[str, float]:
        return {"items (nodes)": self.node_count, "pairs (edges)": self.edge_count,
                "baskets": self.basket_count, "density": round(self.density(), 4)}

    def to_frame(self, associations: list[Association]) -> pd.DataFrame:
        return pd.DataFrame([a.as_dict() for a in associations],
                            columns=["item", "also_bought", "baskets_together",
                                     "support", "confidence", "lift"])

    def to_networkx(self, top_items: int | None = None, min_count: int = 1) -> nx.Graph:
        """Copy as a networkx graph (for drawing), optionally only the top_items most bought."""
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


def _require_whole_number(value: object, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise DataValidationError(f"{label} must be a whole number >= 1, got {value!r}.")
