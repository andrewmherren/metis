from app.config import Settings
from app.llm.factory import build_llm, resolve_models
from app.tutor.service import Tutor


def build_tutor(settings: Settings) -> Tutor:
    tutor_model, grader_model = resolve_models(settings)
    return Tutor(build_llm(settings), tutor_model=tutor_model, grader_model=grader_model)
