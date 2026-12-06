"""방통 예시 대화를 기록한다: 제목·장르·한 줄 아이디어로 시작해서 안내 에이전트와 대화하며 7단계를 채우고,
반동인물이 처음 나오는 에피소드를 눌러 시트 → 기승전결 순으로 구체화한다.
결과는 examples/demo_session.json 으로 저장되고, 웹 화면의 '예시 대화 재생'이 키 없이 그대로 보여 준다.

작가 역할은 이 스크립트가 맡는다(미리 정한 입력과, 선택지 중 고르는 간단한 규칙).
에이전트 쪽은 실제 웹과 같은 엔드포인트 함수(app/main.py)를 그대로 부른다.

    PLANNER_PROVIDER=gemini PLANNER_GEMINI_THINKING=high python scripts/record_session.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app.main as m  # noqa: E402
from planner import guide as gd, llm  # noqa: E402
from planner.bible import Store  # noqa: E402
from planner.schemas import STAGES  # noqa: E402

SETTINGS = {"title": "삼국지 방통이 싸가지를 숨김", "genre": "대체역사", "target_episodes": 300,
            "idea": "현대인이 삼국지의 방통으로 환생해, 형주 권력 다툼 속에서 싸가지를 숨기고 살아남는다"}
# 작가가 안내의 질문에 답하는 말 (필수 설정 칸으로 들어간다)
ANSWERS = [
    "형주는 채모가 미는 유종 세력, 유기 세력, 제갈량이 물밑에서 불러들인 유비 세력의 3파전 정치극",
    "초반 위기: 방통이 채부인과 유종의 밀회를 목격하고 기절, 채모에게 장수-조조 전선으로 강제 복무를 보내진다",
]
X_IDEA = "방통은 입신양명에서 위민으로, 제갈량은 충의에서 서주 대학살 뒤 복수귀로 흑화해서 둘이 X자로 엇갈렸으면 해"
CAST_IDEA = "감녕은 유쾌한 사이코이자 사이다 감초로, 전선에서 방통과 엮였으면 해. 제갈량이 유비 세력에 들어간 이유는 복수"
EP_IDEA = "끊는 지점은 감녕이 방통을 배신하는 척하는 순간으로 해 줘. 정치극이 쾅쾅 터지게"

store = Store(ROOT / "data" / "session.db")
m.store = store
events: list[dict] = []
history: list[dict] = []
t0 = time.time()


def log(*a):
    print(f"[{time.time() - t0:5.0f}s]", *a, flush=True)


def state(pid):
    b = store.load(pid)
    pending = {str(s): p for s in STAGES if (p := store.load_proposal(pid, s))}
    return {"bible": b, "pending": pending}


def ask(pid, user_input="", focus=""):
    r = m.project_guide(pid, m.GuideIn(user_input=user_input, focus=focus, history=history), None, None)
    t = r["turn"]
    events.append({"kind": "guide", "focus": focus, "turn": t, "completeness": r["completeness"]})
    history.append({"role": "agent", "text": t["message"]})
    log("안내:", t["source"], t["message"][:80], "|", [o["label"] for o in t["options"]])
    return t


def say(text, how="input", focus=""):
    events.append({"kind": "author", "text": text, "how": how, "focus": focus})
    history.append({"role": "author", "text": text})
    log("작가:", text[:80])


def run(pid, o):
    """선택지 하나를 웹과 같은 엔드포인트로 실행한다."""
    say(o["label"], "click")
    t = time.time()
    out: dict = {}
    try:
        if o["action"] == "propose":
            used = (llm.Usage.input_tokens, llm.Usage.output_tokens)  # 엔드포인트가 사용량을 0으로 되돌리므로 누적해 둔다
            p = m.stage_propose(pid, o["stage"], m.ProposeIn(feedback=o.get("feedback", "")), None, None)
            llm.Usage.input_tokens += used[0]
            llm.Usage.output_tokens += used[1]
            out = {"summary": f"{o['stage']}단계 {STAGES[o['stage']]['name']} {len(p['options'])}안, 재제안 {p['revisions']}회"}
        elif o["action"] == "choose":
            m.stage_choose(pid, o["stage"], m.ChooseIn(option=o["option_index"]))
            out = {"summary": f"{o['stage']}단계 {o['option_index'] + 1}안 확정"}
        elif o["action"] == "edit":
            r = m.bible_edit(pid, m.EditIn(request=o["request"]), None, None)
            out = {"summary": r["message"], "checks": r.get("checks", {}), "restored": r.get("restored", [])}
        elif o["action"] == "set":
            m.bible_set(pid, m.SetIn(path=o["path"], value=o["value"]))
            out = {"summary": f"{o['path']} 에 저장하고 잠금"}
    except Exception as e:  # 기록은 끊지 않고 실패도 남긴다
        out = {"summary": f"실패: {type(e).__name__}: {getattr(e, 'detail', e)}"[:300], "error": True}
    events.append({"kind": "result", "action": o["action"], "label": o["label"], "seconds": round(time.time() - t),
                   **out, **state(pid)})
    log("결과:", out["summary"][:100])


def answer(pid, q, text):
    say(text, "answer")
    m.bible_set(pid, m.SetIn(path=q["path"], value=text))
    events.append({"kind": "result", "action": "set", "label": q["question"], "summary": f"{q['path']} 에 저장하고 잠금",
                   **state(pid)})


def pick(t, action, stage=None):
    return next((o for o in t["options"] if o["action"] == action and (stage is None or o["stage"] == stage)), None)


def best_choice(pid, t, stage, prefer=(), avoid=()):
    """작가 대신 고르기: 작가 의도에 맞는 낱말이 많고 어긋나는 낱말이 적은 안, 같으면 규칙 위반이 적은 안."""
    prop = store.load_proposal(pid, stage)
    opts = [o for o in t["options"] if o["action"] == "choose" and o["stage"] == stage]
    if not opts:  # 안내가 고르기 선택지를 앞에 두지 않았으면 전부 후보로
        opts = [{"action": "choose", "stage": stage, "option_index": i, "label": f"{i + 1}안 확정"} for i in range(len(prop["options"]))]

    def score(o):
        i = o["option_index"]
        text = json.dumps(prop["options"][i], ensure_ascii=False)
        fails = sum(not v["passed"] for v in prop["reports"][i])
        return (-sum(text.count(w) for w in prefer) + 3 * sum(text.count(w) for w in avoid), fails)
    return min(opts, key=score)


def stage_step(pid, stage, prefer=()):
    t = ask(pid)
    o = pick(t, "propose", stage) or {"action": "propose", "stage": stage, "label": f"{STAGES[stage]['name']} 제안 받기", "feedback": ""}
    run(pid, o)
    t = ask(pid)
    run(pid, best_choice(pid, t, stage, prefer))


def main():
    pid = m.create(m.ProjectSettings(**SETTINGS))["id"]
    events.append({"kind": "start", "settings": SETTINGS, **state(pid)})
    log("시작", pid)

    # 1. 한 줄 아이디어 → 질문에 답 → X자 교차 아이디어를 말하고 셀링포인트 제안
    t = ask(pid)
    qs = [q for q in t["questions"] if q["path"].startswith("settings.must_keep")]
    for text in ANSWERS:
        if qs:  # 안내가 물어본 칸에 답한다
            answer(pid, qs[0], text)
        else:  # 묻지 않았으면 작가가 먼저 말하고, '필수 설정으로 남기기'를 고른다
            say(text)
            t = ask(pid, user_input=text)
            run(pid, next((o for o in t["options"] if o["action"] == "set"), None) or
                {"action": "set", "path": "settings.must_keep[+]", "value": text, "label": "이 내용을 필수 설정으로 남기기"})
    say(X_IDEA)
    t = ask(pid, user_input=X_IDEA)
    run(pid, next((o for o in t["options"] if o["action"] == "set"), None) or
        {"action": "set", "path": "settings.must_keep[+]", "value": X_IDEA, "label": "이 내용을 필수 설정으로 남기기"})
    t = ask(pid)
    run(pid, pick(t, "propose", 1) or {"action": "propose", "stage": 1, "label": "셀링포인트 제안 받기", "feedback": ""})
    t = ask(pid)
    run(pid, best_choice(pid, t, 1, prefer=("위민", "교차", "엇갈", "X자", "복수귀"), avoid=("방통의 흑화", "흑화 천재", "흑화한 방통")))

    # 2. 로그라인
    stage_step(pid, 2)

    # 3. 인물 설계 전에 감녕·제갈량 설정을 말하고 필수 설정으로 남긴다
    say(CAST_IDEA)
    t = ask(pid, user_input=CAST_IDEA)
    keep = next((o for o in t["options"] if o["action"] == "set"), None) or \
        {"action": "set", "path": "settings.must_keep[+]", "value": CAST_IDEA, "label": "이 내용을 필수 설정으로 남기기"}
    run(pid, keep)
    stage_step(pid, 3, prefer=("감녕",))
    for s in range(4, 8):
        stage_step(pid, s, prefer=("감녕", "채부인", "유종"))

    # 7단계 뒤: 반동인물이 처음 나오는 장의 에피소드를 누른다 → 안내가 그 인물(시트·첫 등장)부터 제안하는지
    ask(pid)
    b = store.load(pid)
    comp = gd.completeness(b)
    eps = [e for e in comp["episodes"] if not e["planned"]]
    appear = gd.first_appearances(b)
    ep = None
    for name, a in sorted(appear.items(), key=lambda x: x[1]["beat"]):
        if not a["antagonist"]:
            continue
        ep = next((e for e in eps if gd.beat_of_episode(b, e["start"]) == a["beat"]), None) or             next((e for e in eps if (gd.beat_of_episode(b, e["start"]) or -1) >= a["beat"]), None)
        if ep:
            log("반동인물 첫 등장:", name, a["beat_name"], ep["key"])
            break
    ep = ep or (eps[0] if eps else None)
    if ep:
        focus = f"episode:{ep['start']}-{ep['end']}"
        say(f"{ep['start']}~{ep['end']}화 '{ep['subtitle']}' 에피소드를 눌렀습니다", "focus", focus)
        t = ask(pid, focus=focus)
        run(pid, t["options"][0])  # 안내가 맨 앞에 둔 것 (반동인물 시트·첫 등장이면 그것)
        for _ in range(2):  # 인물 쪽이 끝나면 에피소드 기승전결
            t = ask(pid, focus=focus)
            o = t["options"][0]
            run(pid, o)
            if o["candidate_id"] == f"episode:{ep['key']}":
                break
        say(EP_IDEA, "input", focus)
        t = ask(pid, user_input=EP_IDEA, focus=focus)
        o = next((x for x in t["options"] if x["candidate_id"] == f"episode:{ep['key']}"), None)
        if o:
            run(pid, o)
    ask(pid)

    meta = {"seconds": round(time.time() - t0), "provider": llm.provider(),
            "model": llm.GEMINI_MODEL if llm.provider() == "gemini" else llm.MODEL,
            "thinking": llm.GEMINI_THINKING, "input_tokens": llm.Usage.input_tokens, "output_tokens": llm.Usage.output_tokens}
    out = {"meta": meta, "events": events}
    (ROOT / "examples" / "demo_session.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    log("저장: examples/demo_session.json", meta)


if __name__ == "__main__":
    main()
