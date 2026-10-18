"""Learner-facing wording for the codes the engine and use cases return (code review #10).

All the sentences live here, at the edge, so another UI (or language) can phrase them its own
way from the same codes. The API sends both: the code to act on, the text to show.
"""

from app.engine import LoadReading, LoadReason, RouteTag
from app.learning import WhyCode

ROUTE_TAGS: dict[RouteTag, str] = {
    RouteTag.MOST_IMPORTANT: "Most important next",
    RouteTag.SHORTEST_TO_GOAL: "Shortest path to your goal",
    RouteTag.ELECTIVE: "Elective",
}


def why(code: WhyCode | None, area: str) -> str:
    """Why this session was picked (shown above it)."""
    match code:
        case WhyCode.CHOSEN:
            return "You chose this."
        case WhyCode.NEXT_IN_AREA:
            return f"The next step in {area}."
        case WhyCode.CONTINUE:
            return "Picking up where you left off."
        case WhyCode.REVIEW:
            return "It's been a while: a quick review so it sticks."
        case WhyCode.VERIFY:
            return "You skipped past this earlier: a quick check that it's solid."
        case WhyCode.PROBE:
            return "Checking what you already know, so the lesson starts at the right level."
        case WhyCode.RETRIEVAL:
            return "A quick refresher on something you learned earlier: recalling helps it stick."
        case WhyCode.RETRIEVAL_RESET:
            return "A quick refresher on something you know, to reset your focus."
        case WhyCode.PRACTICE:
            return "You chose to practice this."
    return ""


def suggestion(target_title: str, leads_to_itself: bool) -> str:
    """Why "Suggest a path" recommends an option."""
    if leads_to_itself:
        return f"“{target_title}” is the most important idea you can learn next."
    return f"It leads to “{target_title}”, the most important idea still ahead of you."


def load_reason(reading: LoadReading) -> str:
    """The learning gauge's one-line reason."""
    match reading.reason:
        case LoadReason.FRESH:
            return "Fresh and ready"
        case LoadReason.SHARP:
            return "Your answers are sharp"
        case LoadReason.ACCURACY:
            return "Accuracy on ideas you'd mastered is dropping"
        case LoadReason.LATENCY:
            return "You're answering more slowly than usual"
        case LoadReason.DAILY:
            hours, minutes = divmod(round(reading.today_minutes), 60)
            spent = f"{hours}h {minutes}m" if hours else f"{minutes} minutes"
            return f"You've studied about {spent} today"
