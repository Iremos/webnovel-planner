"""웹 데모 백엔드.

BYOK: 요청 헤더 X-LLM-Provider(claude|gemini) 와 X-LLM-Key 로 방문자의 키를 받는다.
키는 그 요청을 처리하는 동안만 쓰고 저장하거나 로그에 남기지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from planner import llm
from planner.agent import _restore_locks, propose, summarize_for_memory
from planner.bible import Store
from planner.editor import edit
from planner.guide import check_episode_plan, guide, rule_based, completeness
from planner.importer import clean_sheet, import_docs, text_of
from planner.rules import RULES
from planner.schemas import STAGES, ProjectSettings

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="웹소설 기획 초안 에이전트")
store = Store()


def use_key(provider: str | None, key: str | None) -> None:
    if provider:
        if provider not in ("claude", "gemini"):
            raise HTTPException(400, "provider 는 claude 또는 gemini")
        llm.REQUEST_PROVIDER.set(provider)
    if key:
        llm.REQUEST_API_KEY.set(key)
    elif not llm.is_mock() and not _server_has_key(provider):
        raise HTTPException(401, "API 키를 입력해 주세요 (오른쪽 위 '키 설정')")


def _server_has_key(provider: str | None) -> bool:
    import os
    if (provider or llm.PROVIDER) == "gemini":
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _llm_errors(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except llm.LLMRefused as e:
        raise HTTPException(422, f"모델이 응답을 거절했습니다: {e}")
    except HTTPException:
        raise
    except Exception as e:  # 키 오류, 한도 초과 등은 메시지만 돌려준다 (키는 포함하지 않음)
        raise HTTPException(502, f"{type(e).__name__}: {str(e)[:300]}")


# ------------------------------------------------------------------ 조회

@app.get("/api/config")
def config():
    return {"mock": llm.is_mock(), "stages": {k: v["name"] for k, v in STAGES.items()},
            "server_key": {"claude": _server_has_key("claude"), "gemini": _server_has_key("gemini")}}


@app.get("/api/rules")
def rules():
    return [r.__dict__ for r in RULES]


@app.get("/api/projects")
def projects():
    return store.list()


@app.get("/api/projects/{pid}")
def project(pid: str):
    try:
        b = store.load(pid)
    except KeyError:
        raise HTTPException(404)
    pending = {s: store.load_proposal(pid, s) for s in STAGES}
    return {"id": pid, "bible": b, "pending": {k: v for k, v in pending.items() if v}, "versions": store.versions(pid)}


@app.get("/api/demo")
def demo():
    """키 없이 보는 예시: 미리 돌려둔 결과."""
    p = ROOT / "examples" / "demo_project.json"
    if not p.exists():
        raise HTTPException(404, "예시가 아직 없습니다")
    return json.loads(p.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 만들기·가져오기

@app.post("/api/projects")
def create(settings: ProjectSettings):
    return {"id": store.create(settings.model_dump())}


@app.post("/api/projects/{pid}/import")
def import_files(pid: str, files: list[UploadFile] = File(...),
                 x_llm_provider: str | None = Header(None), x_llm_key: str | None = Header(None)):
    use_key(x_llm_provider, x_llm_key)
    docs = []
    tmp = ROOT / "data" / "uploads" / pid
    tmp.mkdir(parents=True, exist_ok=True)
    for f in files:
        name = Path(f.filename or "file").name
        if Path(name).suffix.lower() not in {".hwp", ".txt", ".md"}:
            continue
        path = tmp / name
        path.write_bytes(f.file.read())
        text = text_of(path)
        kind = "캐릭터 시트" if "캐릭터" in path.stem else ("원고" if "화" in path.stem else "메모")
        if kind == "캐릭터 시트":
            text = clean_sheet(text)
        docs.append({"name": name, "kind": kind, "text": text[:20000]})
        path.unlink()
    if not docs:
        raise HTTPException(400, "hwp, txt, md 파일을 올려주세요")
    result = _llm_errors(import_docs, docs)
    b = store.load(pid)
    b["imported"] = result.model_dump()
    store.replace(pid, b, "agent", f"기존 자료 가져오기: {', '.join(d['name'] for d in docs)}")
    return b["imported"]


# ------------------------------------------------------------------ 단계 진행

class ProposeIn(BaseModel):
    feedback: str = ""


@app.post("/api/projects/{pid}/stages/{stage}/propose")
def stage_propose(pid: str, stage: int, body: ProposeIn,
                  x_llm_provider: str | None = Header(None), x_llm_key: str | None = Header(None)):
    if stage not in STAGES:
        raise HTTPException(404)
    use_key(x_llm_provider, x_llm_key)
    b = store.load(pid)
    for s in range(1, stage):
        if b.get(STAGES[s]["key"]) is None:
            raise HTTPException(409, f"{s}단계({STAGES[s]['name']})를 먼저 확정해 주세요")
    llm.Usage.reset()
    out = _llm_errors(propose, b, stage, body.feedback)
    out["usage"] = {"input_tokens": llm.Usage.input_tokens, "output_tokens": llm.Usage.output_tokens}
    store.save_proposal(pid, stage, out)
    return out


class ChooseIn(BaseModel):
    option: int = 0
    antagonist: int | None = None  # 3단계: 반동인물 두 안 중 하나만 남길 때


@app.post("/api/projects/{pid}/stages/{stage}/choose")
def stage_choose(pid: str, stage: int, body: ChooseIn):
    prop = store.load_proposal(pid, stage)
    if not prop:
        raise HTTPException(404, "제안이 없습니다")
    if not 0 <= body.option < len(prop["options"]):
        raise HTTPException(400)
    value: Any = prop["options"][body.option]
    if stage == 3 and body.antagonist is not None:
        value = dict(value)
        value["antagonists"] = [value["antagonists"][body.antagonist]]
    mem = summarize_for_memory(stage, prop, body.option)
    b = store.commit_stage(pid, STAGES[stage]["key"], value, mem, prop["reports"][body.option],
                           f"{stage}단계 {STAGES[stage]['name']} 확정")
    return b


class SetIn(BaseModel):
    path: str
    value: Any
    lock: bool = True


@app.patch("/api/projects/{pid}/bible")
def bible_set(pid: str, body: SetIn):
    return store.author_set(pid, body.path, body.value, body.lock)


class LockIn(BaseModel):
    path: str
    locked: bool


@app.post("/api/projects/{pid}/lock")
def bible_lock(pid: str, body: LockIn):
    return store.set_lock(pid, body.path, body.locked)


class EditIn(BaseModel):
    request: str


@app.post("/api/projects/{pid}/edit")
def bible_edit(pid: str, body: EditIn,
               x_llm_provider: str | None = Header(None), x_llm_key: str | None = Header(None)):
    use_key(x_llm_provider, x_llm_key)
    before = store.load(pid)
    out = _llm_errors(edit, store, pid, body.request)
    after_edit(pid, before, out)
    return out


def after_edit(pid: str, before: dict, out: dict) -> None:
    """수정 요청 뒤: 작가가 쓴 인물 칸을 되돌리고, 바뀐 에피소드 기승전결을 코드 규칙으로 검사해 남긴다."""
    b = store.load(pid)
    notes = []
    if b.get("cast"):
        fixed = _restore_locks(3, b["cast"], b)
        if fixed:
            notes.append("작가 칸 복원: " + ", ".join(fixed[:6]))
    changed = [k for k, v in (b.get("episode_plans") or {}).items() if (before.get("episode_plans") or {}).get(k) != v]
    checks = {}
    for k in changed:
        try:
            checks[k] = check_episode_plan(b, k)
        except (KeyError, TypeError, AttributeError) as e:
            checks[k] = [{"rule_id": "FORMAT", "passed": False, "severity": "fail", "reason": f"기승전결 형식이 맞지 않음: {e}"}]
        b.setdefault("stage_reports", {})[f"episode_plans.{k}"] = checks[k]
    if notes or changed:
        store.replace(pid, b, "agent", "수정 뒤 검사" + (" · " + "; ".join(notes) if notes else ""))
    out["checks"] = checks
    out["restored"] = notes


class GuideIn(BaseModel):
    user_input: str = ""
    focus: str = ""
    history: list[dict] = []


@app.post("/api/projects/{pid}/guide")
def project_guide(pid: str, body: GuideIn,
                  x_llm_provider: str | None = Header(None), x_llm_key: str | None = Header(None)):
    """다음 할 일 안내. 키가 없으면 코드만으로 만든 안내를 돌려준다(동작은 같고 설명만 단순)."""
    try:
        b = store.load(pid)
    except KeyError:
        raise HTTPException(404)
    pending = {s: p for s in STAGES if (p := store.load_proposal(pid, s))}
    if x_llm_provider:
        llm.REQUEST_PROVIDER.set(x_llm_provider)
    if x_llm_key:
        llm.REQUEST_API_KEY.set(x_llm_key)
    if not (x_llm_key or llm.is_mock() or _server_has_key(x_llm_provider)):
        return {"turn": rule_based(b, pending, body.focus, body.user_input).model_dump(), "completeness": completeness(b, pending)}
    try:
        return guide(b, pending, body.user_input, body.focus, body.history)
    except Exception:  # 안내는 실패해도 흐름이 끊기지 않게 코드 안내로 대신한다
        return {"turn": rule_based(b, pending, body.focus, body.user_input).model_dump(), "completeness": completeness(b, pending)}


@app.get("/api/demo_session")
def demo_session():
    """키 없이 보는 예시 대화: 미리 기록해 둔 대화를 그대로 재생한다."""
    p = ROOT / "examples" / "demo_session.json"
    if not p.exists():
        raise HTTPException(404, "예시 대화가 아직 없습니다")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/projects/{pid}/versions/{no}")
def version(pid: str, no: int):
    return store.load_version(pid, no)


# ------------------------------------------------------------------ 화면

app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")
