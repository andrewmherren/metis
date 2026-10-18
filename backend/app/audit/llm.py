"""AuditedLLM: a decorator around any StructuredLLM that records every model call."""

import time
from typing import Any

from pydantic import BaseModel

from app import audit
from app.llm.client import Effort, PartialCallback, StructuredLLM, T
from app.llm.research import Researcher, Source


class AuditedLLM:
    def __init__(self, inner: StructuredLLM, provider: str) -> None:
        self._inner = inner
        self._provider = provider

    def generate(
        self, *, system: str, prompt: str, output_type: type[T], model: str, effort: Effort
    ) -> T:
        return self._call(
            "generate",
            dict(system=system, prompt=prompt, output_type=output_type, model=model, effort=effort),
        )

    def generate_streaming(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_partial: PartialCallback,
    ) -> T:
        kwargs = dict(
            system=system,
            prompt=prompt,
            output_type=output_type,
            model=model,
            effort=effort,
            on_partial=on_partial,
        )
        return self._call("generate_streaming", kwargs)

    def _call(self, method: str, kwargs: dict[str, Any]) -> Any:
        task = kwargs["output_type"].__name__
        meta = {
            "task": task,
            "provider": self._provider,
            "model": kwargs["model"],
            "effort": kwargs["effort"],
            "streaming": method == "generate_streaming",
        }
        sent = {"system": kwargs["system"], "prompt": kwargs["prompt"]}
        started = time.perf_counter()
        try:
            result: BaseModel = getattr(self._inner, method)(**kwargs)
        except Exception as exc:
            audit.record(
                audit.Kind.LLM_CALL,
                f"{task} via {kwargs['model']} failed: {type(exc).__name__}",
                data={**meta, "error": f"{type(exc).__name__}: {exc}"},
                sensitive=sent,
                duration_ms=_ms(started),
            )
            raise
        audit.record(
            audit.Kind.LLM_CALL,
            f"{task} via {kwargs['model']}",
            data=meta,
            sensitive={**sent, "output": result.model_dump()},
            duration_ms=_ms(started),
        )
        return result


class AuditedResearcher:
    """Records every web search for citations like any other model call (TECH_SPEC D33)."""

    def __init__(self, inner: Researcher, provider: str) -> None:
        self._inner = inner
        self._provider = provider

    def research(self, *, system: str, prompt: str, model: str) -> list[Source]:
        meta = {"task": "Research", "provider": self._provider, "model": model}
        sent = {"system": system, "prompt": prompt}
        started = time.perf_counter()
        try:
            sources = self._inner.research(system=system, prompt=prompt, model=model)
        except Exception as exc:
            audit.record(
                audit.Kind.LLM_CALL,
                f"Research via {model} failed: {type(exc).__name__}",
                data={**meta, "error": f"{type(exc).__name__}: {exc}"},
                sensitive=sent,
                duration_ms=_ms(started),
            )
            raise
        audit.record(
            audit.Kind.LLM_CALL,
            f"Research via {model}: {len(sources)} sources",
            data={**meta, "sources": [source.url for source in sources]},
            sensitive={**sent, "output": [source.to_json() for source in sources]},
            duration_ms=_ms(started),
        )
        return sources


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
