from datetime import UTC, datetime

import pytest

from app.engine import Concept, ConceptGraph

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def concept(cid: str, *prereqs: str) -> Concept:
    return Concept(id=cid, title=cid.replace("_", " ").title(), prerequisites=frozenset(prereqs))


@pytest.fixture
def investing() -> ConceptGraph:
    """A small stock-investing curriculum.

    shares → markets → price → pe_ratio
    shares → earnings ─────────↗
    price → diversification
    """
    return ConceptGraph(
        [
            concept("shares"),
            concept("markets", "shares"),
            concept("earnings", "shares"),
            concept("price", "markets"),
            concept("pe_ratio", "price", "earnings"),
            concept("diversification", "price"),
        ]
    )
