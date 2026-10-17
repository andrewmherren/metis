from app.config import Settings
from app.llm.factory import build_llm, resolve_models
from app.tutor.fake_llm import FakeTutorLLM
from app.tutor.service import Tutor


def build_tutor(settings: Settings) -> Tutor:
    if settings.llm_provider == "fake":
        # Built here rather than in app/llm: the fake knows the tutor's schemas.
        llm = FakeTutorLLM(stream_delay=settings.fake_stream_delay)
        return Tutor(llm, tutor_model="fake", grader_model="fake")
    tutor_model, grader_model = resolve_models(settings)
    return Tutor(build_llm(settings), tutor_model=tutor_model, grader_model=grader_model)
