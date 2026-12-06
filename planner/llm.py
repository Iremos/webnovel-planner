"""Claude 호출을 한곳에 모은다.

- 구조화 출력: 단계마다 Pydantic 형식을 강제해서 받는다.
- 거절 대비: 서버 측 fallback 을 켠다.
- PLANNER_MOCK=1 이면 API 없이 examples/mock 의 저장된 응답을 돌려준다(테스트·화면 개발용).
"""
from __future__ import annotations

import contextvars
import json
import os
import time
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

PROVIDER = os.environ.get("PLANNER_PROVIDER", "claude")  # claude | gemini
MODEL = os.environ.get("PLANNER_MODEL", "claude-opus-5-5")
GEMINI_MODEL = os.environ.get("PLANNER_GEMINI_MODEL", "gemini-3.5-flash-lite")
# Gemini 3.x thinking_level: minimal | low | medium | high (모델마다 허용 값이 다름). 비우면 모델 기본값
GEMINI_THINKING = os.environ.get("PLANNER_GEMINI_THINKING", "")
EFFORT = os.environ.get("PLANNER_EFFORT", "high")
BETAS = ["server-side-fallback-2026-07-01"]
MOCK_DIR = Path(__file__).resolve().parent.parent / "examples" / "mock"

T = TypeVar("T", bound=BaseModel)


class LLMRefused(RuntimeError):
    pass


def is_mock() -> bool:
    return os.environ.get("PLANNER_MOCK") == "1"


# BYOK: 웹 요청마다 방문자의 키를 여기에 넣는다. 키는 저장하거나 로그에 남기지 않는다.
REQUEST_API_KEY: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_api_key", default=None)
REQUEST_PROVIDER: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_provider", default=None)


def provider() -> str:
    return REQUEST_PROVIDER.get() or PROVIDER
_env_client = None


def client():
    import anthropic
    key = REQUEST_API_KEY.get()
    if key:
        return anthropic.Anthropic(api_key=key)
    global _env_client
    if _env_client is None:
        _env_client = anthropic.Anthropic()  # 로컬 실행: ANTHROPIC_API_KEY 또는 ant auth login
    return _env_client


class Usage:
    input_tokens = 0
    output_tokens = 0

    @classmethod
    def add(cls, u) -> None:
        cls.input_tokens += getattr(u, "input_tokens", 0) or 0
        cls.output_tokens += getattr(u, "output_tokens", 0) or 0

    @classmethod
    def cost_usd(cls) -> float:
        # Claude Opus 5.5 기준: 입력 $4, 출력 $20 / 100만 토큰 (Gemini 는 요금이 달라 참고용)
        return cls.input_tokens * 4e-6 + cls.output_tokens * 20e-6

    @classmethod
    def reset(cls) -> None:
        cls.input_tokens = cls.output_tokens = 0


def structured(system: str, user: str, schema: type[T], mock_key: str, max_tokens: int = 32000) -> T:
    """system/user 프롬프트로 schema 형식의 결과를 받는다."""
    if is_mock():
        path = MOCK_DIR / f"{mock_key}.json"
        return schema.model_validate(json.loads(path.read_text(encoding="utf-8")))

    if provider() == "gemini":
        return _gemini_structured(system, user, schema)

    with client().beta.messages.stream(
        model=MODEL,
        max_tokens=max_tokens,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": EFFORT},
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    ) as stream:
        resp = stream.get_final_message()
    Usage.add(resp.usage)
    if resp.stop_reason == "refusal":
        raise LLMRefused(str(getattr(resp, "stop_details", "")))
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("응답이 max_tokens 에서 잘렸습니다")
    parsed = getattr(resp, "parsed_output", None)
    if parsed is None:
        text = "".join(b.text for b in resp.content if b.type == "text")
        parsed = schema.model_validate_json(text)
    return parsed


def _gemini_structured(system: str, user: str, schema: type[T]) -> T:
    from google import genai
    from google.genai import types

    key = REQUEST_API_KEY.get()
    gclient = genai.Client(api_key=key) if key else genai.Client()  # 로컬: GEMINI_API_KEY
    from google.genai import errors

    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
        thinking_config=types.ThinkingConfig(thinking_level=GEMINI_THINKING.upper()) if GEMINI_THINKING else None,
    )
    tries = 8
    for attempt in range(tries):
        try:
            resp = gclient.models.generate_content(model=GEMINI_MODEL, contents=user, config=config)
            if resp.text or attempt >= 3:
                break
            time.sleep(5)  # 빈 응답도 가끔 나온다: 한 번 더
        except errors.ServerError:  # 503 등 일시적 과부하: 잠시 기다렸다가 다시
            if attempt >= 3:
                raise
            time.sleep(15 * (attempt + 1))
        except errors.ClientError as e:  # 429: 분당 요청 한도. 알려 준 만큼 기다렸다가 다시
            if getattr(e, "code", None) != 429 or attempt == tries - 1:
                raise
            time.sleep(35 + 5 * attempt)
    um = getattr(resp, "usage_metadata", None)
    if um is not None:
        Usage.input_tokens += um.prompt_token_count or 0
        Usage.output_tokens += (um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)
    if not resp.text:
        raise LLMRefused(f"Gemini 응답이 비어 있음: {getattr(resp, 'prompt_feedback', '')}")
    return schema.model_validate_json(resp.text)
