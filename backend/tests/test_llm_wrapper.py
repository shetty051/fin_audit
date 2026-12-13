"""Tests for the centralized GeminiLLMClient wrapper (retries, budget, repair, errors)."""

from types import SimpleNamespace

from google.genai import errors
from pydantic import BaseModel

from app.core.config import Settings
from app.core.llm import GeminiLLMClient, RunBudgetTracker


class _DemoSchema(BaseModel):
    answer: str
    count: int


def _fake_response(text: str, p_tok: int = 10, o_tok: int = 5):
    return SimpleNamespace(
        text=text,
        usage_metadata=SimpleNamespace(
            prompt_token_count=p_tok,
            candidates_token_count=o_tok,
            total_token_count=p_tok + o_tok,
        ),
    )


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, gemini_api_key="test-key", **overrides)


def test_missing_api_key_returns_typed_error() -> None:
    llm = GeminiLLMClient(settings=Settings(_env_file=None, gemini_api_key=""))
    res = llm.generate_structured("hi", _DemoSchema)
    assert res.ok is False
    assert res.error is not None
    assert res.error.error_code == "MISSING_API_KEY"


def test_structured_output_tracks_calls_tokens_and_latency() -> None:
    captured: dict = {}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            captured["model"] = model
            captured["schema"] = config.response_schema
            return _fake_response('{"answer": "ok", "count": 2}', p_tok=12, o_tok=8)

    llm = GeminiLLMClient(
        settings=_settings(gemini_model_id="gemini-4-hydrogen"),
        client=SimpleNamespace(models=FakeModels()),
    )
    tracker = RunBudgetTracker(max_calls=6)
    res = llm.generate_structured("test", _DemoSchema, tracker=tracker)

    assert res.ok is True
    assert res.parsed == _DemoSchema(answer="ok", count=2)
    assert captured["model"] == "gemini-4-hydrogen"
    assert tracker.calls == 1
    assert tracker.prompt_tokens == 12
    assert tracker.output_tokens == 8
    assert tracker.total_tokens == 20
    assert tracker.total_latency_ms >= 0.0


def test_exponential_backoff_retries_on_429_and_5xx() -> None:
    sleeps: list[float] = []
    attempts = {"n": 0}

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise errors.APIError(429, {"error": {"message": "rate limit"}})
            if attempts["n"] == 2:
                raise errors.APIError(503, {"error": {"message": "unavailable"}})
            return _fake_response('{"answer": "recovered", "count": 1}')

    llm = GeminiLLMClient(
        settings=_settings(llm_max_retries=2),
        sleep_fn=sleeps.append,
        client=SimpleNamespace(models=FakeModels()),
    )
    res = llm.generate_structured("retry please", _DemoSchema)

    assert res.ok is True
    assert res.parsed == _DemoSchema(answer="recovered", count=1)
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]


def test_quota_exhausted_returns_typed_error_after_retries() -> None:
    class FakeModels:
        def generate_content(self, *, model, contents, config):
            raise errors.APIError(429, {"error": {"message": "quota exceeded"}})

    llm = GeminiLLMClient(
        settings=_settings(llm_max_retries=1),
        sleep_fn=lambda _: None,
        client=SimpleNamespace(models=FakeModels()),
    )
    res = llm.generate_structured("quota test", _DemoSchema)

    assert res.ok is False
    assert res.error is not None
    assert res.error.error_code == "QUOTA_EXHAUSTED"


def test_daily_quota_429_does_not_waste_retries() -> None:
    attempts = {"n": 0}
    sleeps: list[float] = []

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            attempts["n"] += 1
            raise errors.APIError(
                429,
                {
                    "error": {
                        "message": "GenerateRequestsPerDayPerProjectPerModel-FreeTier exceeded"
                    }
                },
            )

    llm = GeminiLLMClient(
        settings=_settings(llm_max_retries=2),
        sleep_fn=sleeps.append,
        client=SimpleNamespace(models=FakeModels()),
    )
    res = llm.generate_structured("daily cap", _DemoSchema)

    assert res.ok is False
    assert res.error is not None
    assert res.error.error_code == "QUOTA_EXHAUSTED"
    assert attempts["n"] == 1
    assert sleeps == []


def test_per_run_call_budget_stops_further_calls() -> None:
    class FakeModels:
        def generate_content(self, *, model, contents, config):
            return _fake_response('{"answer": "ok", "count": 1}')

    llm = GeminiLLMClient(settings=_settings(), client=SimpleNamespace(models=FakeModels()))
    tracker = RunBudgetTracker(max_calls=2)

    assert llm.generate_structured("1", _DemoSchema, tracker=tracker).ok is True
    assert llm.generate_structured("2", _DemoSchema, tracker=tracker).ok is True
    third = llm.generate_structured("3", _DemoSchema, tracker=tracker)

    assert third.ok is False
    assert third.error is not None
    assert third.error.error_code == "BUDGET_EXHAUSTED"
    assert tracker.calls == 2


def test_one_json_repair_retry_recovers_and_stops_after_second_failure() -> None:
    responses = iter(['{bad json', '{"answer": "fixed", "count": 7}'])

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            return _fake_response(next(responses))

    llm = GeminiLLMClient(settings=_settings(), client=SimpleNamespace(models=FakeModels()))
    tracker = RunBudgetTracker(max_calls=6)
    res = llm.generate_structured("bad first", _DemoSchema, tracker=tracker)

    assert res.ok is True
    assert res.parsed == _DemoSchema(answer="fixed", count=7)
    assert res.calls_used == 2
    assert tracker.calls == 2

    always_bad = iter(['{bad1', '{bad2', '{"answer": "never reached", "count": 1}'])

    class AlwaysBadModels:
        def generate_content(self, *, model, contents, config):
            return _fake_response(next(always_bad))

    llm_bad = GeminiLLMClient(
        settings=_settings(), client=SimpleNamespace(models=AlwaysBadModels())
    )
    fail_res = llm_bad.generate_structured("always bad", _DemoSchema)
    assert fail_res.ok is False
    assert fail_res.error is not None
    assert fail_res.error.error_code == "INVALID_JSON"
    assert fail_res.calls_used == 2
