"""Minutes of active use, reported by the browser (TECH_SPEC D70)."""

from fastapi import APIRouter, status

from app.api.deps import ActivityDep, MemberDep

router = APIRouter(prefix="/api")


@router.post("/activity", status_code=status.HTTP_204_NO_CONTENT)
def active_minute(principal: MemberDep, activity: ActivityDep) -> None:
    """A minute of use: the app was in front of the learner and they'd done something
    recently. A visitor has nothing to count yet (no learner until they agree, D67)."""
    if principal.learner_id is not None:
        activity.minute(principal.learner_id)
