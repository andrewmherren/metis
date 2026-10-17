"""Interactive terminal demo of the full loop against the configured LLM provider.

    docker compose exec backend python -m app.tutor.demo "stock investing"

Not part of the app; a quick way to judge real lessons before the UI exists.
"""

import sys
from datetime import UTC, datetime

from app.config import ConfigError, get_settings
from app.engine import LearnerModel, pick_next_concept
from app.llm.factory import resolve_models
from app.tutor.factory import build_tutor


def main(topic: str) -> None:
    settings = get_settings()
    try:
        tutor = build_tutor(settings)
    except ConfigError as exc:
        sys.exit(str(exc))

    tutor_model, grader_model = resolve_models(settings)
    print(f"Provider: {settings.llm_provider} (tutor: {tutor_model}, grader: {grader_model})")
    print(f"Building a curriculum for {topic!r}...")
    graph = tutor.generate_concept_graph(topic)
    print(f"\n{len(graph)} concepts, in teaching order:")
    for i, concept in enumerate(graph, 1):
        prereqs = ", ".join(sorted(concept.prerequisites)) or "none"
        print(f"  {i:2}. {concept.title}  (needs: {prereqs})")

    learner = LearnerModel()
    while (step := pick_next_concept(graph, learner, datetime.now(UTC))) is not None:
        concept = graph[step.concept_id]
        print(f"\n=== {concept.title} [{step.reason}] ===")
        lesson = tutor.write_lesson(graph, concept.id, learner.mastered())
        print(f"\n{lesson.explanation}\n\nExample: {lesson.example}\n\n{lesson.check_question}")
        answer = input("\nYour answer (blank to quit): ").strip()
        if not answer:
            break
        grade = tutor.grade_answer(graph, concept.id, lesson.check_question, answer)
        state = learner.record_answer(concept.id, grade.score, datetime.now(UTC))
        print(f"\nScore {grade.score:.2f} → mastery {state.mastery:.2f}\n{grade.feedback}")
        for m in grade.misconceptions:
            print(f"  - {m}")


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or "stock investing")
