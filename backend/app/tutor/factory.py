from app.audit.llm import AuditedLLM
from app.config import Settings
from app.llm.factory import build_llm, resolve_models
from app.tutor.fake_llm import FakeTutorLLM
from app.tutor.service import Tutor


def build_tutor(settings: Settings) -> Tutor:
    """The tutor on the configured provider, with every model call audited."""
    if settings.llm_provider == "fake":
        # Built here rather than in app/llm: the fake knows the tutor's schemas.
        llm = AuditedLLM(FakeTutorLLM(stream_delay=settings.fake_stream_delay), "fake")
        return Tutor(llm, tutor_model="fake", grader_model="fake")
    tutor_model, grader_model = resolve_models(settings)
    llm = AuditedLLM(build_llm(settings), settings.llm_provider)
    return Tutor(llm, tutor_model=tutor_model, grader_model=grader_model)
