import pytest

from app.engine import ConceptGraph, GraphError

from .conftest import concept


def test_teaching_order_puts_prerequisites_first_and_follows_input_order_on_ties(investing):
    assert investing.order == (
        "shares",
        "markets",
        "earnings",
        "price",
        "pe_ratio",
        "diversification",
    )
    for cid in investing.order:
        for prereq in investing.prerequisites_of(cid):
            assert investing.rank(prereq) < investing.rank(cid)


def test_input_order_need_not_be_topological():
    graph = ConceptGraph([concept("b", "a"), concept("a")])
    assert graph.order == ("a", "b")


def test_dependents_are_what_a_concept_unlocks(investing):
    assert investing.dependents_of("shares") == {"markets", "earnings"}
    assert investing.dependents_of("diversification") == frozenset()


def test_is_unlocked_requires_every_prerequisite(investing):
    assert investing.is_unlocked("shares", set())
    assert not investing.is_unlocked("pe_ratio", {"shares", "markets", "price"})
    assert investing.is_unlocked("pe_ratio", {"shares", "markets", "price", "earnings"})


def test_iteration_and_lookup(investing):
    assert [c.id for c in investing] == list(investing.order)
    assert len(investing) == 6
    assert "price" in investing
    assert investing["price"].prerequisites == {"markets"}


@pytest.mark.parametrize(
    ("concepts", "message"),
    [
        ([concept("a"), concept("a")], "Duplicate concept id"),
        ([concept("a", "a")], "lists itself"),
        ([concept("a", "missing")], "unknown prerequisites"),
        ([concept("a", "c"), concept("b", "a"), concept("c", "b")], "cycle"),
    ],
    ids=["duplicate", "self-loop", "unknown-prereq", "cycle"],
)
def test_invalid_graphs_are_rejected(concepts, message):
    with pytest.raises(GraphError, match=message):
        ConceptGraph(concepts)


def test_cycle_error_names_the_stuck_concepts_only():
    with pytest.raises(GraphError) as excinfo:
        ConceptGraph([concept("root"), concept("x", "root", "y"), concept("y", "x")])
    assert "['x', 'y']" in str(excinfo.value)
    assert "root" not in str(excinfo.value)


def test_empty_graph_is_valid():
    assert ConceptGraph([]).order == ()
