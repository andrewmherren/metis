"""The grading eval's harness (TECH_SPEC D90): its cases parse, and it scores as described.
The eval itself runs by hand against a real provider; these never call a model."""

from collections import Counter

from app.llm import LLMError
from app.tutor import CheckTurn
from evals.grading import run
from evals.grading.run import Case, Result, Summary, Verdict, grade, load_cases


def case(expected: Verdict = "pass", kind="right", id="c") -> Case:
    return Case(id, "T", "Concept", "Summary", "Point", "Q?", "A.", expected, kind)


def test_the_cases_parse_and_cover_every_kind_on_every_topic():
    cases, _reviewed = load_cases()
    assert len(cases) >= 80
    by_topic = Counter(c.topic for c in cases)
    assert len(by_topic) >= 4 and min(by_topic.values()) >= 10
    for topic in by_topic:
        kinds = {c.kind for c in cases if c.topic == topic}
        assert kinds == set(run.KINDS), topic
    assert all(c.note for c in cases if c.kind == "partial")  # every judgment call explained


class _Grader:
    """A tutor whose check returns what it's given."""

    def __init__(self, turn: CheckTurn | Exception) -> None:
        self.turn = turn

    def continue_check(self, *args, **kwargs) -> CheckTurn:
        if isinstance(self.turn, Exception):
            raise self.turn
        return self.turn


def turn(done=True, score=0.9) -> CheckTurn:
    return CheckTurn(done=done, score=score, reply="Feedback.", misconceptions=[])


def test_a_check_is_a_pass_a_fail_or_a_follow_up():
    assert grade(_Grader(turn(score=run.PASSING)), case()).outcome == "pass"  # type: ignore[arg-type]
    assert grade(_Grader(turn(score=0.3)), case()).outcome == "fail"  # type: ignore[arg-type]
    assert grade(_Grader(turn(done=False)), case()).outcome == "follow_up"  # type: ignore[arg-type]
    assert grade(_Grader(LLMError("down")), case()).outcome == "error"  # type: ignore[arg-type]


def test_a_follow_up_counts_as_not_passed():
    assert Result(case("fail"), "follow_up").agrees  # a wrong answer, asked about again
    assert not Result(case("pass"), "follow_up").agrees  # a right answer that wasn't passed
    assert Result(case("fail"), "pass").false_pass


def test_partly_right_answers_dont_count_toward_the_bar():
    clear = [Result(case(id=str(i)), "pass") for i in range(9)] + [
        Result(case("fail", id="w"), "fail")
    ]
    partial = [Result(case("pass", "partial", id="p"), "fail")]
    summary = Summary(clear + partial, reviewed=True)
    assert summary.agreement == 1.0 and summary.false_pass_rate == 0.0 and summary.meets_bar
    assert "1/1 agree" not in summary.line() and "partly right 0/1 agree" in summary.line()


def test_the_bar_is_90_percent_and_at_most_5_percent_false_passes():
    right = [Result(case(id=f"r{i}"), "pass") for i in range(20)]
    wrong = [Result(case("fail", "wrong", id=f"w{i}"), "fail") for i in range(19)]
    passed_wrong = Result(case("fail", "wrong", id="w19"), "pass")
    summary = Summary([*right, *wrong, passed_wrong])
    assert summary.agreement > 0.9 and summary.false_pass_rate == 0.05 and summary.meets_bar
    worse = Summary([*right, *wrong[:-1], passed_wrong, Result(case("fail", id="w20"), "pass")])
    assert not worse.meets_bar
    assert "labels not reviewed yet" in summary.line()


def test_an_error_never_meets_the_bar():
    assert not Summary([Result(case(), "pass"), Result(case(id="e"), "error")]).meets_bar


def test_no_wrong_answers_means_no_false_passes():
    summary = Summary([Result(case(id=str(i)), "pass") for i in range(3)], reviewed=True)
    assert summary.false_pass_rate == 0.0 and summary.meets_bar
