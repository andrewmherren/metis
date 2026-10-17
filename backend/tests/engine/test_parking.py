import pytest

from app.engine import ParkingLot

from .conftest import T0


def test_parked_questions_resurface_with_their_concept(investing):
    lot = ParkingLot(investing)
    lot.park("  Is a high P/E bad?  ", "pe_ratio", T0)
    lot.park("Why do I need many stocks?", "diversification", T0)

    [question] = lot.questions_for("pe_ratio")
    assert question.question == "Is a high P/E bad?"
    assert question.asked_at == T0
    assert lot.questions_for("shares") == []


def test_release_removes_a_concepts_questions(investing):
    lot = ParkingLot(investing)
    lot.park("Is a high P/E bad?", "pe_ratio", T0)
    lot.park("What's a good P/E?", "pe_ratio", T0)
    lot.park("Why do I need many stocks?", "diversification", T0)

    assert len(lot.release("pe_ratio")) == 2
    assert lot.questions_for("pe_ratio") == []
    assert len(lot) == 1


def test_rejects_unknown_concepts_and_empty_questions(investing):
    lot = ParkingLot(investing)
    with pytest.raises(KeyError):
        lot.park("Options?", "options_trading", T0)
    with pytest.raises(ValueError):
        lot.park("   ", "shares", T0)
