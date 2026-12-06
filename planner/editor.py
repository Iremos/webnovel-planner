"""수정 요청 에이전트: 작가의 자연어 요청("반동인물을 더 입체적으로")을 받아
도구로 바이블을 읽고, 잠금을 지키며 고치고, 규칙을 다시 검사한 뒤 결과를 보고한다.

Claude 와 Gemini 둘 다에서 돌도록, 도구 호출을 구조화 출력(한 번에 행동 하나)으로 구현했다.
"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from . import llm
from .agent import check_context
from .bible import LockedError, Store, get_at, parse_path
from .rules import run_code_checks
from .schemas import STAGES

MAX_STEPS = 10

EDITOR_SYSTEM = """당신은 웹소설 기획 편집 에이전트입니다. 작가의 요청에 따라 스토리 바이블(JSON)을 고칩니다.
한 번에 행동 하나를 고릅니다.
- read_bible: path 의 값을 읽습니다 (빈 path 는 전체 목차).
- update_field: path 에 value_json(JSON 값)을 씁니다. 작가가 잠근 칸은 거부되니 다른 방법을 찾거나 작가에게 알립니다.
- run_checks: stage(1~7)의 작법 규칙을 코드로 검사합니다.
- finish: message 로 작가에게 무엇을 바꿨고 왜 그랬는지 보고하고 끝냅니다.
원칙: 본문(대사·서술)을 쓰지 않습니다. 요청과 관련된 칸만 고칩니다. 고치기 전에 반드시 읽습니다.
경로 예: cast.antagonists[0].inner.trauma, structure.beats[9].summary"""


class EditAction(BaseModel):
    action: Literal["read_bible", "update_field", "run_checks", "finish"]
    path: str = ""
    value_json: str = Field(default="", description="update_field 일 때 쓸 값 (JSON 문자열)")
    stage: int = 0
    reason: str = Field(default="", description="이 행동을 하는 이유 한 줄")
    message: str = Field(default="", description="finish 일 때 작가에게 보낼 보고")


def _toc(bible: dict) -> dict:
    toc = {}
    for k, v in bible.items():
        if isinstance(v, dict):
            toc[k] = list(v.keys())
        elif isinstance(v, list):
            toc[k] = f"list[{len(v)}]"
        else:
            toc[k] = "비어 있음" if v is None else type(v).__name__
    return toc


def run_tool(store: Store, pid: str, a: EditAction) -> str:
    bible = store.load(pid)
    if a.action == "read_bible":
        if not a.path:
            return json.dumps({"목차": _toc(bible), "잠긴 칸": bible["locks"]}, ensure_ascii=False)
        try:
            return json.dumps(get_at(bible, a.path), ensure_ascii=False)[:6000]
        except (KeyError, IndexError, TypeError):
            return f"오류: '{a.path}' 경로가 없습니다"
    if a.action == "update_field":
        try:
            value = json.loads(a.value_json)
        except json.JSONDecodeError:
            value = a.value_json
        try:
            store.agent_set(pid, a.path, value, a.reason)
            return f"저장함: {a.path}"
        except LockedError as e:
            return f"거부됨: {e}"
        except (KeyError, IndexError, TypeError) as e:
            return f"오류: {e}"
    if a.action == "run_checks":
        if a.stage not in STAGES or bible.get(STAGES[a.stage]["key"]) is None:
            return "오류: 확정된 단계가 아닙니다"
        data = bible[STAGES[a.stage]["key"]]
        vs = run_code_checks(a.stage, data, check_context(bible))
        return json.dumps([v.model_dump() for v in vs], ensure_ascii=False)
    return ""


def edit(store: Store, pid: str, request: str) -> dict:
    transcript: list[dict] = []
    for step in range(MAX_STEPS):
        history = "\n".join(
            f"[{i + 1}] 행동: {json.dumps(t['action'], ensure_ascii=False)}\n    결과: {t['result']}"
            for i, t in enumerate(transcript))
        user = f"## 작가 요청\n{request}\n\n## 지금까지의 행동과 결과\n{history or '(없음)'}\n\n다음 행동 하나를 고르세요."
        a = llm.structured(EDITOR_SYSTEM, user, EditAction, mock_key=f"edit_{step}", max_tokens=8000)
        if a.action == "finish":
            return {"message": a.message, "steps": transcript}
        transcript.append({"action": a.model_dump(exclude_defaults=True), "result": run_tool(store, pid, a)})
    return {"message": "단계 한도에 도달해 멈췄습니다. 지금까지 바꾼 내용을 확인해 주세요.", "steps": transcript}
