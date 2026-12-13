"""Single Gemini generative LLM wrapper with structured output, budget, and retries.

This module is the ONLY place in FinAudit that calls Gemini generative models.
It enforces per-run call budgets, exponential backoff with jitter on 429/5xx
errors, call/token/latency counters, one JSON-repair retry on malformed output,
and typed error returns for graceful template degradation.
"""

import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)
_DAILY_LOCK = threading.Lock()
_DAILY_COUNTS: dict[str, int] = {}


def _today_utc() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%d")


def get_daily_llm_calls(day: str | None = None) -> int:
    """Return total Gemini generative calls attempted today (UTC)."""
    key = day or _today_utc()
    with _DAILY_LOCK:
        return _DAILY_COUNTS.get(key, 0)


def reset_daily_llm_calls() -> None:
    """Reset the in-process daily LLM call counter (intended for tests)."""
    with _DAILY_LOCK:
        _DAILY_COUNTS.clear()


def _try_consume_daily_cap(cap: int) -> bool:
    key = _today_utc()
    with _DAILY_LOCK:
        used = _DAILY_COUNTS.get(key, 0)
        if used >= cap:
            return False
        _DAILY_COUNTS[key] = used + 1
        return True


@dataclass
class RunBudgetTracker:
    """Mutable per-run counters enforcing the maximum Gemini call budget."""

    max_calls: int = 6
    calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    total_latency_ms: float = 0.0
    last_error_code: str | None = None

    @property
    def remaining_calls(self) -> int:
        return max(0, self.max_calls - self.calls)


class LLMError(BaseModel):
    """Typed error returned when Gemini cannot complete a structured request."""

    error_code: str
    message: str
    retryable: bool = False


class LLMResult[T: BaseModel](BaseModel):
    """Outcome of a structured Gemini generation call."""

    ok: bool
    parsed: Any = None
    raw_text: str = ""
    error: LLMError | None = None
    calls_used: int = 0
    tokens_used: int = 0
    latency_ms: float = 0.0


def _extract_status_code(exc: Exception) -> int | None:
    """Read HTTP status code from google-genai APIError or generic exceptions."""
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def _is_retryable_error(status_code: int | None, exc: Exception) -> bool:
    """Return True for transient 5xx or per-minute 429s, False for daily quota exhaustion."""
    if status_code is not None and 500 <= status_code < 600:
        return True
    if status_code == 429:
        text = str(exc)
        return "PerDay" not in text and "GenerateRequestsPerDay" not in text
    return False


class GeminiLLMClient:
    """Thin structured-output client around google-genai with backoff and repair."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
        client: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._sleep = sleep_fn
        self._injected_client = client

    def _get_client(self) -> Any:
        if self._injected_client is not None:
            return self._injected_client
        return genai.Client(api_key=self.settings.gemini_api_key)

    def _invoke_with_backoff[T: BaseModel](
        self,
        prompt: str,
        response_schema: type[T],
        system_instruction: str,
        tracker: RunBudgetTracker,
    ) -> tuple[str | None, int, float, LLMError | None]:
        """Execute one logical Gemini call with exponential backoff + jitter on 429/5xx."""
        if tracker.remaining_calls <= 0:
            tracker.last_error_code = "BUDGET_EXHAUSTED"
            return (
                None,
                0,
                0.0,
                LLMError(
                    error_code="BUDGET_EXHAUSTED",
                    message=f"Per-run LLM call budget ({tracker.max_calls}) exhausted.",
                    retryable=False,
                ),
            )

        if not _try_consume_daily_cap(self.settings.llm_daily_call_cap):
            tracker.last_error_code = "DAILY_CAP_EXHAUSTED"
            logger.warning(
                "Global daily LLM call cap (%s) exhausted; degrading to template mode.",
                self.settings.llm_daily_call_cap,
            )
            return (
                None,
                0,
                0.0,
                LLMError(
                    error_code="DAILY_CAP_EXHAUSTED",
                    message=(
                        f"Global daily LLM call cap ({self.settings.llm_daily_call_cap}) exhausted."
                    ),
                    retryable=False,
                ),
            )

        client = self._get_client()
        max_attempts = 1 + self.settings.llm_max_retries
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=response_schema,
            system_instruction=system_instruction or None,
            temperature=0.0,
        )

        tracker.calls += 1
        last_error: LLMError | None = None

        for attempt in range(max_attempts):
            started = time.perf_counter()
            try:
                response = client.models.generate_content(
                    model=self.settings.gemini_model_id,
                    contents=prompt,
                    config=config,
                )
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                usage = getattr(response, "usage_metadata", None)
                p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                o_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                t_tok = int(getattr(usage, "total_token_count", 0) or (p_tok + o_tok))

                tracker.prompt_tokens += p_tok
                tracker.output_tokens += o_tok
                tracker.total_tokens += t_tok
                tracker.total_latency_ms = round(tracker.total_latency_ms + elapsed_ms, 2)
                return str(getattr(response, "text", "") or ""), t_tok, elapsed_ms, None

            except (errors.APIError, Exception) as exc:
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                tracker.total_latency_ms = round(tracker.total_latency_ms + elapsed_ms, 2)
                status_code = _extract_status_code(exc)
                retryable = _is_retryable_error(status_code, exc)
                err_code = "QUOTA_EXHAUSTED" if status_code == 429 else "API_ERROR"
                tracker.last_error_code = err_code
                last_error = LLMError(
                    error_code=err_code,
                    message=f"Gemini API error (status={status_code}): {exc}",
                    retryable=retryable,
                )
                if not retryable or attempt + 1 >= max_attempts:
                    break
                delay = (1.5 * (2**attempt)) + random.uniform(0.0, 0.5)
                logger.warning(
                    "Transient Gemini error (status=%s); retrying in %.2fs.",
                    status_code,
                    delay,
                )
                self._sleep(delay)

        return None, 0, 0.0, last_error

    def generate_structured[T: BaseModel](
        self,
        prompt: str,
        response_schema: type[T],
        *,
        system_instruction: str = "",
        tracker: RunBudgetTracker | None = None,
    ) -> LLMResult[T]:
        """Generate and validate Pydantic JSON output with at most one JSON repair retry."""
        active_tracker = tracker or RunBudgetTracker(max_calls=self.settings.llm_run_call_budget)

        if not self.settings.gemini_api_key.strip() and self._injected_client is None:
            active_tracker.last_error_code = "MISSING_API_KEY"
            return LLMResult(
                ok=False,
                error=LLMError(
                    error_code="MISSING_API_KEY",
                    message="GEMINI_API_KEY is not configured; falling back gracefully.",
                    retryable=False,
                ),
            )

        raw_text, tokens, latency_ms, call_err = self._invoke_with_backoff(
            prompt, response_schema, system_instruction, active_tracker
        )
        if call_err is not None or raw_text is None:
            no_charge = {"BUDGET_EXHAUSTED", "DAILY_CAP_EXHAUSTED"}
            used = 1 if call_err and call_err.error_code not in no_charge else 0
            return LLMResult(ok=False, error=call_err, calls_used=used)

        try:
            parsed = response_schema.model_validate_json(raw_text)
            return LLMResult(
                ok=True,
                parsed=parsed,
                raw_text=raw_text,
                calls_used=1,
                tokens_used=tokens,
                latency_ms=latency_ms,
            )
        except (ValidationError, ValueError) as first_exc:
            if active_tracker.remaining_calls <= 0:
                return LLMResult(
                    ok=False,
                    raw_text=raw_text,
                    error=LLMError(
                        error_code="BUDGET_EXHAUSTED",
                        message=f"Invalid JSON and no budget left for repair retry: {first_exc}",
                    ),
                    calls_used=1,
                    tokens_used=tokens,
                    latency_ms=latency_ms,
                )

            repair_prompt = (
                "The previous JSON output failed schema validation.\n"
                f"Validation error: {first_exc}\n"
                f"Previous output:\n{raw_text}\n\n"
                "Return ONLY valid JSON matching the required schema."
            )
            rep_text, rep_tokens, rep_latency, rep_err = self._invoke_with_backoff(
                repair_prompt, response_schema, system_instruction, active_tracker
            )
            total_tok = tokens + rep_tokens
            total_lat = round(latency_ms + rep_latency, 2)
            if rep_err is not None or rep_text is None:
                return LLMResult(
                    ok=False,
                    raw_text=raw_text,
                    error=rep_err,
                    calls_used=2,
                    tokens_used=total_tok,
                    latency_ms=total_lat,
                )
            try:
                parsed = response_schema.model_validate_json(rep_text)
                return LLMResult(
                    ok=True,
                    parsed=parsed,
                    raw_text=rep_text,
                    calls_used=2,
                    tokens_used=total_tok,
                    latency_ms=total_lat,
                )
            except (ValidationError, ValueError) as repair_exc:
                return LLMResult(
                    ok=False,
                    raw_text=rep_text,
                    error=LLMError(
                        error_code="INVALID_JSON",
                        message=f"JSON repair retry failed schema validation: {repair_exc}",
                    ),
                    calls_used=2,
                    tokens_used=total_tok,
                    latency_ms=total_lat,
                )
