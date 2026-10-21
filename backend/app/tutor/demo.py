"""Interactive terminal demo of the full loop against the configured LLM provider.

    docker compose exec backend python -m app.tutor.demo "stock investing"

Not part of the app; a quick way to judge real lessons and checks without the UI.
"""

import sys
from datetime import UTC, datetime

from app.config import ConfigError, get_settings
from app.engine import Choice, LearnerModel, PickerState, Rest, pick_next_concept
from app.llm.factory import tier_models
from app.tutor import Turn
from app.tutor.factory import build_tutor

MAX_FOLLOW_UPS = 2


def main(topic: str) -> None:
    settings = get_settings()
    try:
        tutor = build_tutor(settings)
    except ConfigError as exc:
        sys.exit(str(exc))

    if settings.llm_provider != "fake":
        tiers = tier_models(settings)
        print(f"Provider: {settings.llm_provider} (smart: {tiers.smart}, fast: {tiers.fast})")
    print(f"Building a curriculum for {topic!r}...")
    graph = tutor.generate_concept_graph(
        topic, on_concept=lambda c: print(f"  + {c.title}  [{c.area}]")
    )
    print(f"\n{len(graph)} concepts. Teaching order:")
    for i, concept in enumerate(graph, 1):
        prereqs = ", ".join(sorted(concept.prerequisites)) or "none"
        print(f"  {i:2}. {concept.title}  [{concept.area}] (needs: {prereqs})")

    learner = LearnerModel()
    focus = None
    while step := pick_next_concept(graph, learner, datetime.now(UTC), PickerState(focus)):
        if isinstance(step, Choice):
            options = [graph[key] for key in step.options]
            print("\nWhich way next?")
            for i, option in enumerate(options, 1):
                print(f"  {i}. {option.title}  [{option.area}]")
            focus = options[int(input("Choose: ") or 1) - 1].id
            continue
        if isinstance(step, Rest):
            break  # only reviews are left, and none is due yet

        concept = graph[step.concept_id]
        print(f"\n=== {concept.title} [{step.reason}] ===")
        lesson = tutor.write_lesson(graph, concept.id, learner.cleared())
        print(f"\n{lesson.explanation}\n\nExample: {lesson.example}")
        transcript = [Turn("tutor", lesson.check_question)]
        while True:
            print(f"\nTUTOR: {transcript[-1].text}")
            answer = input("YOU (blank to quit): ").strip()
            if not answer:
                return
            transcript.append(Turn("learner", answer))
            must_finish = sum(t.role == "learner" for t in transcript) > MAX_FOLLOW_UPS
            turn = tutor.continue_check(graph, concept.id, transcript, must_finish)
            transcript.append(Turn("tutor", turn.reply))
            if turn.done:
                break
        state = learner.record_lesson_answer(concept.id, turn.score, datetime.now(UTC))
        print(f"\nTUTOR: {turn.reply}\nScore {turn.score:.2f} → {state.standing}")


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or "stock investing")
