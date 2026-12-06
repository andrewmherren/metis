import uuid

import pytest

from app import audit
from app.audit.context import bind
from app.audit.llm import AuditedLLM
from app.audit.redaction import redact
from app.llm import LLMError
from app.llm.client import T
from app.tutor.schemas import CheckQuestion


@pytest.fixture
def sink():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.FULL)
    yield sink
    audit.configure(audit.NullSink(), audit.AuditLevel.OFF)


def test_full_level_keeps_sensitive_text_and_standard_reduces_it_to_a_length():
    sensitive = {"answer": "my private answer", "messages": [1, 2, 3]}
    assert redact(sensitive, audit.AuditLevel.FULL) == sensitive
    assert redact(sensitive, audit.AuditLevel.STANDARD) == {
        "answer": "<redacted: 17 chars>",
        "messages": "<redacted: 3 items>",
    }


def test_events_carry_the_context_ids(sink):
    cid, lid = uuid.uuid4(), uuid.uuid4()
    with bind(request_id="req-1", curriculum_id=cid):
        audit.record(audit.Kind.DECISION, "picked", lesson_id=lid, data={"x": 1})
    [event] = sink.events
    assert (event.request_id, event.curriculum_id, event.lesson_id) == ("req-1", cid, lid)
    assert event.data == {"x": 1}


def test_standard_level_records_metadata_but_not_learner_text():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.STANDARD)
    audit.record(audit.Kind.RESULT, "scored", data={"score": 0.9}, sensitive={"answer": "secret"})
    assert sink.events[0].data == {"score": 0.9, "answer": "<redacted: 6 chars>"}
    audit.configure(audit.NullSink(), audit.AuditLevel.OFF)


def test_standard_level_leaves_out_every_id():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.FULL)
    learner, cid, lid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    path = f"/api/curricula/{cid}/lessons/{lid}"
    with bind(level=audit.AuditLevel.STANDARD, learner_id=learner, curriculum_id=cid):
        audit.record(audit.Kind.REQUEST, f"POST {path} → 200", lesson_id=lid, data={"path": path})
    [event] = sink.events
    assert (event.learner_id, event.curriculum_id, event.lesson_id) == (None, None, None)
    assert event.summary == "POST /api/curricula/<id>/lessons/<id> → 200"
    assert event.data == {"path": "/api/curricula/<id>/lessons/<id>"}
    audit.configure(audit.NullSink(), audit.AuditLevel.OFF)


def test_off_records_nothing():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.OFF)
    audit.record(audit.Kind.DECISION, "skipped")
    assert sink.events == []


def test_the_learners_own_level_wins_over_the_default():
    sink = audit.MemorySink()
    audit.configure(sink, audit.AuditLevel.FULL)
    with audit.bind(level=audit.AuditLevel.OFF):
        audit.record(audit.Kind.DECISION, "their choice: off")
    with audit.bind(level=audit.AuditLevel.STANDARD):
        audit.record(audit.Kind.RESULT, "kept", sensitive={"answer": "secret"})
    [event] = sink.events
    assert event.summary == "kept" and "secret" not in str(event.data)


def test_a_failing_sink_never_breaks_the_caller():
    class Broken:
        def write(self, event):
            raise RuntimeError("db down")

    audit.configure(Broken(), audit.AuditLevel.FULL)
    audit.record(audit.Kind.DECISION, "still fine")  # no exception
    audit.configure(audit.NullSink(), audit.AuditLevel.OFF)


class StubLLM:
    def __init__(self, error=None):
        self.error = error

    def generate(self, *, output_type: type[T], **kwargs) -> T:
        if self.error:
            raise self.error
        return output_type.model_validate(CheckQuestion(question="Why?"))

    def generate_streaming(self, **kwargs):
        raise NotImplementedError


def test_audited_llm_records_each_call_with_prompt_output_and_timing(sink):
    llm = AuditedLLM(StubLLM(), "ollama")
    llm.generate(system="sys", prompt="ask", output_type=CheckQuestion, model="m", effort="low")

    [event] = sink.of_kind("llm_call")
    assert event.summary == "CheckQuestion via m"
    assert event.data["provider"] == "ollama"
    assert event.data["prompt"] == "ask"
    assert event.data["output"] == {"question": "Why?"}
    assert event.duration_ms is not None


def test_audited_llm_records_failures_and_reraises(sink):
    llm = AuditedLLM(StubLLM(error=LLMError("boom")), "ollama")
    with pytest.raises(LLMError):
        llm.generate(system="s", prompt="p", output_type=CheckQuestion, model="m", effort="low")
    [event] = sink.of_kind("llm_call")
    assert "failed" in event.summary
    assert event.data["error"] == "LLMError"
    assert event.data["message"] == "boom"  # in `sensitive`: an error can echo the prompt
