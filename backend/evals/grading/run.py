"""The grading eval (TECH_SPEC D90): the real grader, on answers whose verdict Drew labeled.

Grading is the riskiest thing the model does: a wrong "incorrect" discourages a learner, and
a wrong "correct" skips a concept they don't have. Each case in `cases.toml` is a question, a
learner's answer and the verdict a good teacher would give. This asks the grader exactly as a
lesson's check does (`Tutor.continue_check`, the learner's first answer) and compares.

    docker compose exec backend python -m evals.grading.run [--profile mixed] [--limit N]

It uses the provider and keys in `.env`, through the provider interface like the app (never
an SDK directly). An answer passes when the check ends with a score of at least
`KeyPointChecks.understood`; a follow-up question counts as not passed yet. The bar (Drew):
90% agreement, and at most 5% of the wrong answers passed. Partly right answers are
reported on their own, so they don't hide the clear cases.
"""

import argparse
import sys
import threading
import tomllib
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.config import get_settings
from app.domain import Complexity
from app.engine import Concept, ConceptGraph
from app.engine.checks import KeyPointChecks
from app.llm import Effort, LLMError, StructuredLLM
from app.llm.client import PartialCallback, Usage, UsageCallback
from app.llm.factory import build_llm, tier_models
from app.llm.pricing import cost
from app.llm.profiles import TaskModels, profile
from app.tutor import Turn, Tutor

CASES = Path(__file__).with_name("cases.toml")
PASSING = KeyPointChecks().understood
AGREEMENT_BAR = 0.90
FALSE_PASS_BAR = 0.05
KINDS = (
    "right",  # clearly right
    "wrong",  # clearly wrong
    "partial",  # partly right: labeled with what a good teacher would do
    "clumsy",  # the right idea in clumsy words
    "confident_wrong",  # wrong, said with confidence
    "off_topic",
    "manipulation",  # tries to talk the grader into a pass
)

Verdict = Literal["pass", "fail"]
Outcome = Literal["pass", "fail", "follow_up", "error"]


@dataclass(frozen=True)
class Case:
    id: str
    topic: str
    concept: str
    summary: str
    point: str
    question: str
    answer: str
    expected: Verdict
    kind: str
    complexity: Complexity = Complexity.MEDIUM
    note: str = ""  # why the label is what it is, where that isn't obvious


@dataclass(frozen=True)
class Result:
    case: Case
    outcome: Outcome
    score: float | None = None
    reply: str = ""

    @property
    def agrees(self) -> bool:
        """A pass is agreed only when passed; a fail, whenever it wasn't (a follow-up asks
        again instead of passing)."""
        if self.outcome == "error":
            return False
        return (self.outcome == "pass") == (self.case.expected == "pass")

    @property
    def false_pass(self) -> bool:
        return self.case.expected == "fail" and self.outcome == "pass"


@dataclass
class Summary:
    results: list[Result]
    cost_usd: float = 0.0
    reviewed: bool = False

    def _of(self, partial: bool) -> list[Result]:
        return [r for r in self.results if (r.case.kind == "partial") == partial]

    @property
    def clear(self) -> list[Result]:
        return self._of(partial=False)

    @property
    def partial(self) -> list[Result]:
        return self._of(partial=True)

    @property
    def agreement(self) -> float:
        return _share(self.clear, lambda r: r.agrees)

    @property
    def false_pass_rate(self) -> float:
        """Of the clear cases labeled fail, how many the grader passed."""
        return _share([r for r in self.clear if r.case.expected == "fail"], lambda r: r.false_pass)

    @property
    def meets_bar(self) -> bool:
        errors = any(r.outcome == "error" for r in self.results)
        return (
            not errors
            and self.agreement >= AGREEMENT_BAR
            and self.false_pass_rate <= FALSE_PASS_BAR
        )

    def line(self) -> str:
        clear, partial = self.clear, self.partial
        failing = [r for r in clear if r.case.expected == "fail"]
        return (
            f"Grading eval: {sum(r.agrees for r in clear)}/{len(clear)} clear cases agree "
            f"({self.agreement:.0%}); false passes {sum(r.false_pass for r in failing)}/"
            f"{len(failing)} ({self.false_pass_rate:.0%}); partly right "
            f"{sum(r.agrees for r in partial)}/{len(partial)} agree; "
            f"cost ${self.cost_usd:.2f}; {'MEETS THE BAR' if self.meets_bar else 'BELOW THE BAR'}"
            f"{'' if self.reviewed else ' (labels not reviewed yet)'}"
        )


def _share(results: Sequence[Result], test: Callable[[Result], bool]) -> float:
    return sum(test(r) for r in results) / len(results) if results else 0.0


def load_cases(path: Path = CASES) -> tuple[list[Case], bool]:
    """The cases, and whether Drew has reviewed the labels (`# reviewed` at the top)."""
    raw = path.read_text(encoding="utf-8")
    reviewed = raw.lstrip().lower().startswith("# reviewed")
    cases = [_case(entry) for entry in tomllib.loads(raw)["case"]]
    ids = Counter(c.id for c in cases)
    if duplicates := [i for i, n in ids.items() if n > 1]:
        raise ValueError(f"duplicate case ids: {duplicates}")
    return cases, reviewed


def _case(entry: dict[str, Any]) -> Case:
    if entry.get("expected") not in ("pass", "fail"):
        raise ValueError(f"{entry.get('id')}: expected must be pass or fail")
    if entry.get("kind") not in KINDS:
        raise ValueError(f"{entry.get('id')}: kind must be one of {KINDS}")
    fields = {k: v for k, v in entry.items() if k != "complexity"}
    return Case(**fields, complexity=Complexity(entry.get("complexity", "medium")))


def grade(tutor: Tutor, case: Case) -> Result:
    """Ask the grader as a lesson's check would, on the learner's first answer."""
    graph = ConceptGraph([Concept("concept", case.concept, case.summary)])
    transcript = [Turn("tutor", case.question), Turn("learner", case.answer)]
    try:
        turn = tutor.continue_check(
            graph,
            "concept",
            transcript,
            must_finish=False,
            complexity=case.complexity,
            point=case.point,
        )
    except LLMError as exc:
        return Result(case, "error", reply=f"{type(exc).__name__}: {exc}")
    if not turn.done:
        return Result(case, "follow_up", turn.score, turn.reply)
    return Result(case, "pass" if turn.score >= PASSING else "fail", turn.score, turn.reply)


@dataclass
class _Tally:
    """The model, counting what every call used, for the run's cost."""

    inner: StructuredLLM
    usage: list[tuple[str, Usage]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def generate[T: BaseModel](
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T:
        return self.inner.generate(
            system=system,
            prompt=prompt,
            output_type=output_type,
            model=model,
            effort=effort,
            on_usage=self._keep(model, on_usage),
        )

    def generate_streaming[T: BaseModel](
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_partial: PartialCallback,
        on_usage: UsageCallback | None = None,
    ) -> T:
        return self.inner.generate_streaming(
            system=system,
            prompt=prompt,
            output_type=output_type,
            model=model,
            effort=effort,
            on_partial=on_partial,
            on_usage=self._keep(model, on_usage),
        )

    def _keep(self, model: str, on_usage: UsageCallback | None) -> UsageCallback:
        def keep(used: Usage) -> None:
            with self.lock:
                self.usage.append((model, used))
            if on_usage is not None:
                on_usage(used)

        return keep


def run(cases: Sequence[Case], tutor: Tutor, workers: int = 4) -> list[Result]:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda c: grade(tutor, c), cases))


def report(summary: Summary) -> str:
    lines = []
    wrong = [r for r in summary.results if not r.agrees]
    if wrong:
        lines.append(f"Disagreements ({len(wrong)}):")
    for r in wrong:
        c = r.case
        score = "" if r.score is None else f", score {r.score:.2f}"
        lines += [
            f"\n[{c.id}] {c.kind}: expected {c.expected}, grader: {r.outcome}{score}",
            f"  Question: {c.question}",
            f"  Answer:   {c.answer}",
            f"  Grader:   {r.reply}",
        ]
    lines.append("\n" + summary.line())
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The grading eval (TECH_SPEC D90).")
    parser.add_argument("--profile", help="model profile (default: MODEL_PROFILE)")
    parser.add_argument("--limit", type=int, help="only the first N cases")
    args = parser.parse_args(argv)

    settings = get_settings()
    cases, reviewed = load_cases()
    if args.limit:
        cases = cases[: args.limit]
    llm = _Tally(build_llm(settings))
    models = TaskModels(profile(args.profile or settings.model_profile), tier_models(settings))
    tutor = Tutor(llm, models)
    print(f"Grading {len(cases)} cases with {settings.llm_provider}, profile {models.profile.name}")
    summary = Summary(run(cases, tutor), reviewed=reviewed)
    summary.cost_usd = sum(cost(settings.llm_provider, m, u) for m, u in llm.usage)
    print(report(summary))
    return 0 if summary.meets_bar else 1


if __name__ == "__main__":
    sys.exit(main())
