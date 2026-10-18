"""Decorators around any StructuredLLM or Researcher that record every model call.

Error messages go in `sensitive`: a provider's error text can echo the prompt (review S7).
"""

import time
from dataclasses import asdict
from typing import Any

from pydantic import BaseModel

from app import audit
from app.llm.client import Effort, PartialCallback, StructuredLLM, T, Usage, UsageCallback
from app.llm.research import Researcher, Source


class _UsageTap:
    """Passes usage on to the caller, keeping a copy for the audit record."""

    def __init__(self, forward: UsageCallback | None) -> None:
        self._forward = forward
        self.seen: Usage | None = None

    def __call__(self, usage: Usage) -> None:
        self.seen = usage
        if self._forward is not None:
            self._forward(usage)

    def fields(self) -> dict[str, Any]:
        return {"usage": asdict(self.seen)} if self.seen else {}


class AuditedLLM:
    def __init__(self, inner: StructuredLLM, provider: str) -> None:
        self._inner = inner
        self._provider = provider

    def generate(
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        model: str,
        effort: Effort,
        on_usage: UsageCallback | None = None,
    ) -> T:
        return self._call(
            "generate",
            dict(system=system, prompt=prompt, output_type=output_type, model=model, effort=effort),
            on_usage,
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
        on_usage: UsageCallback | None = None,
    ) -> T:
        kwargs = dict(
            system=system,
            prompt=prompt,
            output_type=output_type,
            model=model,
            effort=effort,
            on_partial=on_partial,
        )
        return self._call("generate_streaming", kwargs, on_usage)

    def _call(self, method: str, kwargs: dict[str, Any], on_usage: UsageCallback | None) -> Any:
        task = kwargs["output_type"].__name__
        meta = {
            "task": task,
            "provider": self._provider,
            "model": kwargs["model"],
            "effort": kwargs["effort"],
            "streaming": method == "generate_streaming",
        }
        sent = {"system": kwargs["system"], "prompt": kwargs["prompt"]}
        tap = _UsageTap(on_usage)
        started = time.perf_counter()
        try:
            result: BaseModel = getattr(self._inner, method)(**kwargs, on_usage=tap)
        except Exception as exc:
            audit.record(
                audit.Kind.LLM_CALL,
                f"{task} via {kwargs['model']} failed: {type(exc).__name__}",
                data={**meta, **tap.fields(), "error": type(exc).__name__},
                sensitive={**sent, "message": str(exc)},
                duration_ms=_ms(started),
            )
            raise
        audit.record(
            audit.Kind.LLM_CALL,
            f"{task} via {kwargs['model']}",
            data={**meta, **tap.fields()},
            sensitive={**sent, "output": result.model_dump()},
            duration_ms=_ms(started),
        )
        return result


class AuditedResearcher:
    """Records every web search for citations like any other model call (TECH_SPEC D33)."""

    def __init__(self, inner: Researcher, provider: str) -> None:
        self._inner = inner
        self._provider = provider

    def research(
        self, *, system: str, prompt: str, model: str, on_usage: UsageCallback | None = None
    ) -> list[Source]:
        meta = {"task": "Research", "provider": self._provider, "model": model}
        sent = {"system": system, "prompt": prompt}
        tap = _UsageTap(on_usage)
        started = time.perf_counter()
        try:
            sources = self._inner.research(system=system, prompt=prompt, model=model, on_usage=tap)
        except Exception as exc:
            audit.record(
                audit.Kind.LLM_CALL,
                f"Research via {model} failed: {type(exc).__name__}",
                data={**meta, **tap.fields(), "error": type(exc).__name__},
                sensitive={**sent, "message": str(exc)},
                duration_ms=_ms(started),
            )
            raise
        audit.record(
            audit.Kind.LLM_CALL,
            f"Research via {model}: {len(sources)} sources",
            data={**meta, **tap.fields(), "sources": [source.url for source in sources]},
            sensitive={**sent, "output": [source.to_json() for source in sources]},
            duration_ms=_ms(started),
        )
        return sources


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
