"""Guardrails validator decisions, with the Hub guard substituted."""

from types import SimpleNamespace

import pytest

from app.middleware import guardrails
from app.middleware.guardrails import GuardrailsValidator, ValidationStatus, guard_llm_call


class StubGuard:
    def __init__(self, score: float = 1.0, error: Exception | None = None):
        self.score, self.error, self.calls = score, error, []

    def parse(self, output, metadata=None):
        self.calls.append((output, metadata))
        if self.error:
            raise self.error
        return SimpleNamespace(hallucination_score=self.score)


def _validator(monkeypatch, guard) -> GuardrailsValidator:
    monkeypatch.setattr(GuardrailsValidator, "_build_guard", lambda self: guard)
    return GuardrailsValidator()


async def test_missing_library_fails_closed(monkeypatch):
    result = await _validator(monkeypatch, None).validate("anything")
    assert result.status is ValidationStatus.REJECT
    assert not result.passed


async def test_grounded_output_passes_and_sources_are_forwarded(monkeypatch):
    guard = StubGuard(score=0.95)
    result = await _validator(monkeypatch, guard).validate("answer", source_context="doc")
    assert result.passed
    assert guard.calls == [("answer", {"sources": ["doc"]})]


async def test_low_score_requests_a_retry(monkeypatch):
    result = await _validator(monkeypatch, StubGuard(score=0.2)).validate("answer")
    assert result.status is ValidationStatus.RETRY
    assert "0.20" in result.message


async def test_guard_error_is_a_failure_not_a_pass(monkeypatch):
    result = await _validator(monkeypatch, StubGuard(error=ValueError("boom"))).validate("x")
    assert result.status is ValidationStatus.FAIL
    assert result.message == "boom"


async def test_guard_llm_call_returns_validated_output(monkeypatch):
    monkeypatch.setattr(GuardrailsValidator, "_build_guard", lambda self: StubGuard(0.99))
    assert await guard_llm_call(lambda prompt: f"echo {prompt}", "hi") == "echo hi"


async def test_guard_llm_call_gives_up_after_bounded_retries(monkeypatch):
    monkeypatch.setattr(GuardrailsValidator, "_build_guard", lambda self: StubGuard(0.1))
    calls = []

    def llm():
        calls.append(1)
        return "ungrounded"

    with pytest.raises(RuntimeError, match="after 2 retries"):
        await guard_llm_call(llm, max_retries=2)
    assert len(calls) == 2


async def test_guard_llm_call_raises_when_rejected(monkeypatch):
    monkeypatch.setattr(GuardrailsValidator, "_build_guard", lambda self: None)
    with pytest.raises(RuntimeError, match="rejected"):
        await guard_llm_call(lambda: "x")


def test_threshold_default_matches_documented_value():
    assert guardrails.HALLUCINATION_THRESHOLD == 0.85
    assert guardrails.MAX_RETRIES == 3
