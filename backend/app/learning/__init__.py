"""Application use cases: orchestrate engine, tutor and database for the learning flow.

Split by use case (TECH_SPEC D31): curricula, the learning path, the lesson conversation,
assessments, tangent questions and the learning gauge, plus background map work. Each takes
the same dependencies (session, tutor, clock, policies) and returns plain views.
"""

from app.learning.assessments import Assessments
from app.learning.background import (
    CurriculumGenerator,
    CurriculumScorer,
    Reassessor,
    resume_interrupted_generation,
)
from app.learning.base import Clock, SessionFactory
from app.learning.curricula import Curricula
from app.learning.errors import Conflict, InvalidInput, LimitReached, NotFound
from app.learning.feedback import Feedback
from app.learning.gauge import LearningGauge
from app.learning.lessons import Lessons
from app.learning.path import Path
from app.learning.policies import LearningPolicies, build_policies
from app.learning.tangents import Tangents
from app.learning.views import (
    AssessmentView,
    ChoiceView,
    ConceptView,
    CourseView,
    CurriculumSummaryView,
    CurriculumView,
    NextResult,
    PastSession,
    QuestionResult,
    ReplyResult,
    RestView,
    RevisitView,
    SessionView,
    UpNext,
    WhyCode,
)

__all__ = [
    "AssessmentView",
    "Assessments",
    "ChoiceView",
    "Clock",
    "ConceptView",
    "CourseView",
    "Conflict",
    "Curricula",
    "Feedback",
    "CurriculumGenerator",
    "CurriculumScorer",
    "CurriculumSummaryView",
    "CurriculumView",
    "InvalidInput",
    "LearningGauge",
    "LearningPolicies",
    "LimitReached",
    "Lessons",
    "NextResult",
    "RestView",
    "NotFound",
    "Path",
    "PastSession",
    "QuestionResult",
    "Reassessor",
    "ReplyResult",
    "RevisitView",
    "SessionFactory",
    "SessionView",
    "Tangents",
    "UpNext",
    "WhyCode",
    "build_policies",
    "resume_interrupted_generation",
]
