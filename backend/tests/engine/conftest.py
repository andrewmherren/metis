from datetime import UTC, datetime

import pytest

from app.engine import Concept, ConceptGraph

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def concept(cid: str, *prereqs: str, area: str = "") -> Concept:
    return Concept(
        id=cid,
        title=cid.replace("_", " ").title(),
        area=area,
        prerequisites=frozenset(prereqs),
    )


@pytest.fixture
def investing() -> ConceptGraph:
    """A small stock-investing curriculum shaped like an inverted tree.

    shares → markets → price → pe_ratio
    shares → earnings ─────────↗
    price → diversification

    Areas: Basics (shares, markets, price), Valuation (earnings, pe_ratio), Risk (diversification)
    """
    return ConceptGraph(
        [
            concept("shares", area="Basics"),
            concept("markets", "shares", area="Basics"),
            concept("earnings", "shares", area="Valuation"),
            concept("price", "markets", area="Basics"),
            concept("pe_ratio", "price", "earnings", area="Valuation"),
            concept("diversification", "price", area="Risk"),
        ]
    )
