"""안내 에이전트: 바이블이 얼마나 구체화됐는지(코드로 계산)와 작가의 입력을 보고 다음 할 일을 제안한다.

나눠 맡는 일
- 코드: 완성도 계산(completeness)과 지금 할 수 있는 다음 걸음 후보(candidates). 후보마다 실제로 부를 동작
  (기존 propose / choose / edit 엔드포인트, 또는 작가가 칸을 채우는 set)이 정해져 있다.
- LLM: 후보 중 2~4개를 골라 작가에게 설명하고, 필요하면 작가에게 물을 질문과 채울 칸 경로를 정한다.
  후보에 없는 동작은 만들 수 없고(검증에서 버린다), 본문(대사·서술)을 쓰지 않는다.
- 키가 없거나(목 모드) LLM 이 실패하면 코드만으로 같은 형식의 안내를 만든다.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import llm
from .agent import known_names
from .rules import run_code_checks
from .schemas import STAGES

ActionKind = Literal["propose", "choose", "edit", "set", "none"]


# ---------------------------------------------------------------- 출력 형식

class GuideOption(BaseModel):
    label: str = Field(description="버튼에 쓸 짧은 말 (25자 안팎)")
    why: str = Field(default="", description="이걸 지금 하면 좋은 이유 한 줄")
    action: ActionKind
    stage: int = 0
    option_index: int = 0
    feedback: str = Field(default="", description="propose 일 때 모델에 넘길 작가 피드백")
    request: str = Field(default="", description="edit 일 때 수정 요청 에이전트에 넘길 요청")
    path: str = Field(default="", description="set 일 때 채울 바이블 경로")
    value: str = Field(default="", description="set 일 때 넣을 값")
    candidate_id: str = ""


class GuideQuestion(BaseModel):
    question: str = Field(description="작가에게 묻는 질문 한 줄")
    path: str = Field(description="답을 넣을 바이블 경로. 목록 끝에 덧붙이려면 [+] (예: settings.must_keep[+])")
    example: str = Field(default="", description="답의 예시 (입력칸 안내 문구)")


class GuideTurn(BaseModel):
    message: str = Field(description="지금 상태와 다음에 할 일을 작가에게 설명하는 2~4문장. 본문(대사·서술)은 쓰지 않는다")
    options: list[GuideOption] = Field(description="선택지 2~4개")
    questions: list[GuideQuestion] = Field(default_factory=list, description="작가에게 물을 질문 0~3개")
    focus: str = Field(default="", description="기획 보드에서 강조할 곳 (예: structure.beats[3], episode:31-33, character:감녕)")
    source: str = Field(default="llm", description="llm 또는 rule (코드만으로 만든 안내)")


class _Pick(BaseModel):
    candidate_id: str = Field(description="후보 목록의 id. 자유 수정 요청이면 'custom'")
    label: str = Field(description="버튼 문구 (25자 안팎)")
    why: str = Field(description="지금 이걸 하면 좋은 이유 한 줄")
    request: str = Field(default="", description="candidate_id 가 custom 이거나 후보 요청을 다듬을 때만: 수정 요청 에이전트에 넘길 요청")
    feedback: str = Field(default="", description="propose 후보일 때 작가 입력을 반영한 피드백 (없으면 빈칸)")


class _LLMOut(BaseModel):
    message: str = Field(description="작가에게 하는 설명 2~4문장. 본문 금지")
    picks: list[_Pick] = Field(description="후보 중 2~4개. 가장 먼저 할 일을 맨 앞에")
    questions: list[GuideQuestion] = Field(default_factory=list, description="꼭 필요할 때만 0~3개")
    focus: str = ""


# ---------------------------------------------------------------- 완성도 (코드)

def _sheet_names(cast: dict | None) -> set[str]:
    if not cast:
        return set()
    sheets = [cast.get("protagonist") or {}, *cast.get("antagonists", []), *cast.get("supporting", [])]
    return {(s.get("name") or "").split()[0] for s in sheets if s.get("name")}


def episodes_of(bible: dict) -> list[dict]:
    """파트 구조의 에피소드를 평평하게. key 는 'ep31-33'."""
    out = []
    for pi, p in enumerate((bible.get("parts") or {}).get("parts", [])):
        for si, sp in enumerate(p.get("subparts", [])):
            for ei, e in enumerate(sp.get("episodes", [])):
                out.append({"key": f"ep{e['start_ep']}-{e['end_ep']}", "start": e["start_ep"], "end": e["end_ep"],
                            "subtitle": e.get("subtitle", ""), "summary": e.get("summary", ""), "part": p.get("title", ""),
                            "path": f"parts.parts[{pi}].subparts[{si}].episodes[{ei}]"})
    return out


def episode_plan(bible: dict, ep: dict) -> dict | None:
    """그 에피소드의 기승전결(사건·화별 장면). 초반 6화는 7단계 결과에서, 나머지는 episode_plans 에서."""
    plans = bible.get("episode_plans") or {}
    if ep["key"] in plans:
        return plans[ep["key"]]
    op = bible.get("opening")
    if op and ep["end"] <= 6:
        chs = [c for c in op.get("chapters", []) if ep["start"] <= c["ep"] <= ep["end"]]
        if chs:
            return {"events": op.get("events", []), "chapters": chs, "from": "opening"}
    return None


def beat_of_episode(bible: dict, start: int) -> int | None:
    beats = (bible.get("structure") or {}).get("beats", [])
    hit = None
    for i, b in enumerate(beats):
        if b["start_ep"] <= start <= max(b["end_ep"], b["start_ep"]):
            hit = i  # 겹치면 뒤쪽(더 구체적인) 장
    return hit


def story_names(bible: dict) -> list[str]:
    """시트가 있거나 작가 자료·인물 관계·갈등 상대로 이름이 나온 인물. 한 줄 아이디어에서 시작해도
    인물 설계(3단계)의 관계도와 '양립할 수 없는 상대'에 나온 이름은 여기서 잡힌다."""
    cast = bible.get("cast") or {}
    raw = list(known_names(bible))
    for r in cast.get("relations", []) or []:
        raw += [r.get("a", ""), r.get("b", "")]
    for s in [cast.get("protagonist") or {}, *cast.get("antagonists", []), *cast.get("supporting", [])]:
        raw += [c.get("with_name", "") for c in s.get("conflict_with_people", []) or []]
    out = set()
    for n in raw:
        parts = (n or "").split()
        if parts and len(parts[0]) >= 2:
            out.add(parts[0])
    return sorted(out)


def first_appearances(bible: dict) -> dict[str, dict]:
    """15단계 장에서 각 인물이 처음 나오는 장, 그리고 반동인물로 나오는지."""
    beats = (bible.get("structure") or {}).get("beats", [])
    names = story_names(bible)
    cast = bible.get("cast") or {}
    ant_names = {(a.get("name") or "").split()[0] for a in cast.get("antagonists", []) if a.get("name")}
    proto = ((cast.get("protagonist") or {}).get("name") or "").split()[:1]
    out: dict[str, dict] = {}
    for i, b in enumerate(beats):
        role = b.get("antagonist_role") or ""
        text = b.get("summary", "") + " " + role
        for n in names:
            if n in text and n not in out:
                # 반동인물: 시트상 반동인물이거나, 그 장의 '반동인물 역할' 문장의 주어로 나옴 (주인공 제외)
                subject = re.search(rf"{re.escape(n)}(?:은|는|이|가|와|과)(?=[\s,]|$)", role) is not None
                out[n] = {"beat": i, "beat_name": b["name"], "antagonist": n not in proto and (n in ant_names or subject)}
    return out


def completeness(bible: dict, pending: dict | None = None) -> dict:
    """바이블의 구체화 상태. LLM 없이 계산하므로 매번 같고 테스트할 수 있다."""
    pending = pending or {}
    stages = []
    next_stage = None
    for s, spec in STAGES.items():
        done = bible.get(spec["key"]) is not None
        waiting = (str(s) in pending or s in pending) and not done
        stages.append({"stage": s, "name": spec["name"], "status": "확정" if done else "제안 대기" if waiting else "비어 있음"})
        if not done and next_stage is None:
            next_stage = s
    eps = episodes_of(bible)
    for e in eps:
        e["planned"] = episode_plan(bible, e) is not None
    sheets = _sheet_names(bible.get("cast"))
    proto = ((bible.get("cast") or {}).get("protagonist") or {}).get("name", "").split()[:1]
    appear = first_appearances(bible)
    missing_sheets = [{"name": n, **a} for n, a in appear.items() if n not in sheets and n not in proto]
    failing = []
    for key, rep in (bible.get("stage_reports") or {}).items():
        for v in rep:
            if not v.get("passed") and v.get("rule_id") != "LOCK-1":
                failing.append({"section": key, "rule_id": v["rule_id"], "reason": v.get("reason", "")})
    keep = (bible.get("settings") or {}).get("must_keep") or []
    later = json.dumps({k: bible.get(k) for k in ("synopsis", "structure", "parts", "opening")}, ensure_ascii=False)
    unreflected = [k for k in keep if bible.get("structure") and not any(w in later for w in _keywords(k, bible))]
    done_n = sum(st["status"] == "확정" for st in stages)
    planned_n = sum(e["planned"] for e in eps)
    score = done_n / len(STAGES) * 70
    if eps:
        score += planned_n / len(eps) * 15
    if appear:
        score += (1 - len(missing_sheets) / len(appear)) * 15
    elif done_n == len(STAGES):
        score += 15
    return {"stages": stages, "next_stage": next_stage, "episodes": eps, "episodes_planned": planned_n,
            "missing_sheets": missing_sheets, "failing_rules": failing, "must_keep_unreflected": unreflected,
            "progress": round(score)}


def _keywords(text: str, bible: dict) -> list[str]:
    """필수 설정 한 줄에서 반영 여부를 볼 낱말: 아는 인물 이름, 없으면 두 글자 이상 낱말 몇 개."""
    names = [n for n in known_names(bible) if n in text]
    if names:
        return names
    return [w for w in text.replace(",", " ").split() if len(w) >= 2][:3]


# ---------------------------------------------------------------- 후보 (코드)

def _label(stage: int, opt: dict, i: int) -> str:
    for k in ("headline", "logline"):
        if opt.get(k):
            t = opt[k]
            return f"{i + 1}안: {t[:30]}{'…' if len(t) > 30 else ''}"
    return "이 제안으로 확정"


SHEET_FORMAT = ("칸은 cast.protagonist 와 같게(name, role, archetype, gender, age_outer, age_inner, appearance, personality, "
                "concept_line, speech_style, backstory[{event, explains}], inner{view_of_world, view_of_self, trauma, gap}, "
                "conflict_with_world, conflict_with_people[{with_name, incompatible_point}], abilities, gimmick, social_relations, "
                "webnovel{cider_points, charm_points, secrets, growth_arc}, why)")
EPISODE_FORMAT = ('형식: {"events": [사건 4개 {"no", "summary", "role_in_subpart": 기/승/전/결}], '
                  '"chapters": [화마다 {"ep", "scenes": [장면 2~4개 {"no", "event_no", "stage": 기/승/전/결, "summary": 40자 안팎 한 줄}], '
                  '"cut_point": 이름 있는 인물이 나오는 구체적 사건 한 줄}]}')


def sheet_request(bible: dict, name: str, antagonist: bool, beat_name: str) -> str:
    imported = [c for c in (bible.get("imported") or {}).get("characters", []) if c.get("name", "").split()[:1] == [name]]
    target = "cast.antagonists[+]" if antagonist else "cast.supporting[+]"
    src = (f"작가 자료(imported.characters)의 '{imported[0]['name']}' 칸은 글자 그대로 옮기고 빈칸만 채워 줘. " if imported else "")
    return (f"'{name}'이(가) 15단계 장 '{beat_name}'에 처음 나오는데 캐릭터 시트가 없어. "
            f"{'반동인물' if antagonist else '조연'} 시트를 만들어 {target} 경로에 추가해 줘. {src}{SHEET_FORMAT}. "
            "주인공과 양립할 수 없는 지점(conflict_with_people)을 꼭 넣고, 본문(대사·서술)은 쓰지 마.")


def sheet_path(bible: dict, name: str) -> str | None:
    cast = bible.get("cast") or {}
    for key in ("antagonists", "supporting"):
        for i, s in enumerate(cast.get(key, []) or []):
            if (s.get("name") or "").split()[:1] == [name]:
                return f"cast.{key}[{i}]"
    return None


def get_sheet(bible: dict, path: str) -> dict | None:
    from .bible import get_at
    try:
        return get_at(bible, path)
    except (KeyError, IndexError, TypeError):
        return None


ENTRANCE_FORMAT = ('{"beat": 장 이름, "episodes": "a~b화", "how": 처음 등장하는 방식 한 줄, "goal_now": 이 시점의 목표, '
                   '"pressure": 주인공을 압박하는 구체적 수단, "weakness": 이 장에서 드러날 약점이나 떡밥}')


def entrance_request(bible: dict, name: str, path: str, appear: dict) -> str:
    beats = (bible.get("structure") or {}).get("beats", [])
    b = beats[appear["beat"]] if appear["beat"] < len(beats) else {}
    return (f"반동인물 '{name}'이(가) 15단계 장 '{appear['beat_name']}'({b.get('start_ep')}~{b.get('end_ep')}화)에서 처음 움직여. "
            f"{path} 시트를 읽고, 그 장의 요약과 반동인물 역할({b.get('antagonist_role', '')})에 맞춰 첫 등장 설계를 "
            f"{path}.first_entrance 경로에 저장해 줘. 형식: {ENTRANCE_FORMAT}. 시트의 다른 칸, 특히 작가가 잠근 칸은 건드리지 말고, "
            "필요하면 inner.gap 이나 conflict_with_people 만 보강해. 본문(대사·서술)은 쓰지 마.")


def episode_request(bible: dict, ep: dict, user_input: str) -> str:
    b = beat_of_episode(bible, ep["start"])
    beat = (bible.get("structure") or {}).get("beats", [])[b]["name"] if b is not None else "-"
    extra = f" 작가 요청: {user_input}" if user_input else ""
    has = episode_plan(bible, ep)
    verb = "다듬어" if has else "짜서"
    return (f"{ep['start']}~{ep['end']}화 에피소드 '{ep['subtitle']}'(15단계 장 '{beat}', 요약: {ep['summary']})의 기승전결을 {verb} "
            f"episode_plans.{ep['key']} 경로에 저장해 줘. {EPISODE_FORMAT}. 한 화에 장면 2~4개, 3화째는 결에서 끊고 1·2화는 결이 아닌 곳에서 끊어. "
            f"앞뒤 에피소드와 15단계 장, 필수 설정과 어긋나지 않게. 본문(대사·서술)은 쓰지 마.{extra}")


def candidates(bible: dict, pending: dict | None, focus: str = "", user_input: str = "") -> list[dict]:
    """지금 할 수 있는 다음 걸음. priority 가 작을수록 먼저."""
    pending = pending or {}
    comp = completeness(bible, pending)
    out: list[dict] = []
    ns = comp["next_stage"]

    def add(cid, priority, label, why, **action):
        out.append({"id": cid, "priority": priority, "label": label, "why": why, **action})

    # 포커스: 에피소드 / 인물 / 장
    focus_ep = None
    if focus.startswith("episode:"):
        key = "ep" + focus.split(":", 1)[1]
        focus_ep = next((e for e in comp["episodes"] if e["key"] == key), None)
    focus_beat = None
    if focus_ep:
        focus_beat = beat_of_episode(bible, focus_ep["start"])
    elif focus.startswith("beat:"):
        focus_beat = int(focus.split(":", 1)[1])

    # 반동인물이 처음 나오는 장에 왔는데 시트가 없으면 시트부터, 시트가 있어도 첫 등장 설계가 없으면 그것부터
    if focus_beat is not None:
        appear = first_appearances(bible)
        for name, a in appear.items():
            path = sheet_path(bible, name)
            if not (a["antagonist"] and path and a["beat"] <= focus_beat):
                continue
            if (get_sheet(bible, path) or {}).get("first_entrance"):
                continue
            add(f"entrance:{name}", 0 if a["beat"] == focus_beat else 0.5, f"{name} 첫 등장 먼저 구체화하기",
                f"반동인물 {name}이(가) '{a['beat_name']}' 장에서 처음 움직입니다. 에피소드를 짜기 전에 이 시점의 목표·압박 방식·약점을 정해 둡니다.",
                action="edit", request=entrance_request(bible, name, path, a))
        for m in comp["missing_sheets"]:
            if m["beat"] <= focus_beat:
                add(f"sheet:{m['name']}", 0 if m["antagonist"] else 2,
                    f"{m['name']} 캐릭터 시트 먼저 만들기",
                    f"{m['beat_name']} 장에 처음 나오는{' 반동인물' if m['antagonist'] else ' 인물'}인데 시트가 없습니다. 이 에피소드에서 움직이려면 먼저 구체화가 필요합니다.",
                    action="edit", request=sheet_request(bible, m["name"], m["antagonist"], m["beat_name"]))
    if focus.startswith("character:"):
        name = focus.split(":", 1)[1]
        m = next((x for x in comp["missing_sheets"] if x["name"] == name), None)
        if m:
            add(f"sheet:{name}", 0, f"{name} 캐릭터 시트 만들기", f"{m['beat_name']} 장에 처음 나옵니다.",
                action="edit", request=sheet_request(bible, name, m["antagonist"], m["beat_name"]))
        else:
            add(f"deepen:{name}", 1, f"{name} 시트 더 구체화하기", "내면·갈등·성장 곡선을 더 날카롭게 합니다.",
                action="edit", request=f"'{name}'의 캐릭터 시트에서 inner, conflict_with_people, webnovel.growth_arc 를 더 구체적으로 다듬어 줘."
                + (f" 작가 요청: {user_input}" if user_input else "") + " 작가가 잠근 칸은 그대로, 본문은 쓰지 마.")
    if focus_ep:
        planned = episode_plan(bible, focus_ep) is not None
        add(f"episode:{focus_ep['key']}", 1,
            f"{focus_ep['start']}~{focus_ep['end']}화 기승전결 {'다듬기' if planned else '같이 짜기'}",
            "사건 4개와 화별 장면, 끊는 지점까지 구체화합니다." if not planned else "작가 요청대로 장면과 끊는 지점을 고칩니다.",
            action="edit", request=episode_request(bible, focus_ep, user_input))

    # 제안이 와 있으면 고르기
    if ns is not None:
        prop = pending.get(str(ns)) or pending.get(ns)
        if prop:
            for i, opt in enumerate(prop.get("options", [])):
                fails = sum(1 for v in prop["reports"][i] if not v["passed"])
                add(f"choose:{ns}:{i}", 3 + i * 0.1, _label(ns, opt, i),
                    f"{STAGES[ns]['name']} {'안' if prop.get('multi') else '제안'}을 확정합니다. 규칙 위반 {fails}건.",
                    action="choose", stage=ns, option_index=i)
            add(f"repropose:{ns}", 4, "다른 방향으로 다시 제안받기",
                "작가 입력을 피드백으로 넣어 다시 제안합니다." if user_input else "마음에 드는 안이 없을 때.",
                action="propose", stage=ns, feedback=user_input)
        else:
            add(f"propose:{ns}", 3, f"{STAGES[ns]['name']} 제안 받기", f"{ns}단계입니다. 앞 단계 결정을 바탕으로 선택지를 만듭니다.",
                action="propose", stage=ns, feedback=user_input)
            add(f"propose-bold:{ns}", 3.5, f"{STAGES[ns]['name']}를 과감한 방향으로 받기",
                "익숙한 장르 문법을 비튼 안을 섞어 달라고 요청합니다.", action="propose", stage=ns,
                feedback=(user_input + " / " if user_input else "") + "익숙한 장르 문법을 비튼 과감한 안을 하나 이상 넣어 줘")

    # 작가가 무언가 말했으면 필수 설정으로 남기기
    if user_input:
        add("keep", 5, "이 내용을 필수 설정으로 남기기", "이후 모든 단계가 지켜야 할 설정으로 바이블에 넣습니다.",
            action="set", path="settings.must_keep[+]", value=user_input)

    # 확정 후: 시트 없는 반동인물, 짜지 않은 에피소드, 실패한 규칙, 반영 안 된 필수 설정
    if ns is None or ns > 5:
        for m in comp["missing_sheets"][:2]:
            if not any(c["id"] == f"sheet:{m['name']}" for c in out):
                add(f"sheet:{m['name']}", 6 if m["antagonist"] else 7, f"{m['name']} 캐릭터 시트 만들기",
                    f"{m['beat_name']} 장에 처음 나오지만 시트가 없습니다.",
                    action="edit", request=sheet_request(bible, m["name"], m["antagonist"], m["beat_name"]))
    if ns is None and not any(c["id"].startswith("entrance:") for c in out):
        appear = first_appearances(bible)
        for name, a in sorted(appear.items(), key=lambda x: x[1]["beat"]):
            path = sheet_path(bible, name)
            if a["antagonist"] and path and not (get_sheet(bible, path) or {}).get("first_entrance"):
                add(f"entrance:{name}", 6.2, f"{name} 첫 등장 구체화하기",
                    f"반동인물 {name}이(가) '{a['beat_name']}' 장에서 처음 움직이는데, 그 시점의 목표·압박 방식이 아직 없습니다.",
                    action="edit", request=entrance_request(bible, name, path, a))
                break
    if ns is None:
        todo = [e for e in comp["episodes"] if not e["planned"]]
        if todo and not focus_ep:
            nxt = todo[0]
            add(f"episode:{nxt['key']}", 6.5, f"{nxt['start']}~{nxt['end']}화 기승전결 짜기",
                "아직 요약만 있는 가장 앞 에피소드입니다.", action="edit", request=episode_request(bible, nxt, user_input))
            # 다음으로 큰 고비: 15단계 장이 바뀌는 첫 에피소드 (예: 중간점)
            b0 = beat_of_episode(bible, nxt["start"])
            jump = next((e for e in todo[1:] if beat_of_episode(bible, e["start"]) not in (None, b0)), None)
            if jump:
                bn = (bible.get("structure") or {}).get("beats", [])[beat_of_episode(bible, jump["start"])]["name"]
                add(f"episode:{jump['key']}", 6.6, f"{jump['start']}~{jump['end']}화 기승전결 짜기 ({bn})",
                    f"다음 장 '{bn}'이 시작되는 에피소드입니다.", action="edit", request=episode_request(bible, jump, user_input))
    for f in comp["failing_rules"][:2]:
        add(f"fix:{f['section']}:{f['rule_id']}", 8, f"{f['rule_id']} 검수 실패 고치기", f["reason"][:80],
            action="edit", request=f"{f['section']} 의 {f['rule_id']} 규칙 실패를 고쳐 줘: {f['reason']} 잠긴 칸은 그대로, 본문은 쓰지 마.")
    for k in comp["must_keep_unreflected"][:1]:
        add("reflect", 8.5, "필수 설정이 빠진 곳 채우기", f"'{k[:40]}'가 구조·에피소드에 보이지 않습니다.",
            action="edit", request=f"필수 설정 '{k}'가 15단계 장과 파트·에피소드에 드러나도록 해당 요약을 고쳐 줘. 본문은 쓰지 마.")
    out.sort(key=lambda c: c["priority"])
    return out


# ---------------------------------------------------------------- 안내 만들기

def _option_from(c: dict, **over) -> GuideOption:
    fields = {k: c[k] for k in ("action", "stage", "option_index", "feedback", "request", "path", "value") if k in c}
    fields.update({k: v for k, v in over.items() if v and k not in ("label", "why")})
    return GuideOption(label=over.get("label") or c["label"], why=over.get("why") or c["why"], candidate_id=c["id"], **fields)


def rule_based(bible: dict, pending: dict | None, focus: str = "", user_input: str = "") -> GuideTurn:
    comp = completeness(bible, pending)
    cands = candidates(bible, pending, focus, user_input)
    ns = comp["next_stage"]
    if ns == 1 and not (bible.get("settings") or {}).get("must_keep"):
        msg = "한 줄 아이디어에서 시작합니다. 먼저 셀링포인트 3안을 받아 방향을 고르고, 꼭 넣고 싶은 설정이 있으면 아래에 적어 주세요."
        qs = [GuideQuestion(question="꼭 넣고 싶은 장면이나 설정이 있나요?", path="settings.must_keep[+]", example="예: 초반에 주인공이 전선으로 끌려간다"),
              GuideQuestion(question="피하고 싶은 전개가 있나요?", path="settings.avoid[+]", example="예: 하렘, 먼치킨 무쌍")]
    elif ns is not None:
        msg = f"{ns}단계 {STAGES[ns]['name']} 차례입니다. 진행률 {comp['progress']}%."
        qs = []
    else:
        msg = (f"7단계가 모두 확정됐습니다. 에피소드 {comp['episodes_planned']}/{len(comp['episodes'])}개에 기승전결이 있고, "
               f"시트가 없는 인물 {len(comp['missing_sheets'])}명. 보드에서 에피소드나 인물을 누르면 그곳부터 같이 구체화합니다.")
        qs = []
    if focus and cands and cands[0]["priority"] <= 1:  # 보드에서 누른 곳이 있으면 그곳 이야기부터
        msg = f"{cands[0]['label']}부터 권합니다. {cands[0]['why']}"
    return GuideTurn(message=msg, options=[_option_from(c) for c in cands[:4]], questions=qs, focus=focus, source="rule")


GUIDE_SYSTEM = """당신은 웹소설 기획을 함께하는 안내 에이전트입니다. 작품의 주인은 작가이고, 당신은 다음 걸음을 제안합니다.
원칙
1. 본문(대사·서술 문장)을 쓰지 않습니다. 설명과 선택지만 씁니다.
2. 선택지는 반드시 주어진 '후보' 중에서 고릅니다(candidate_id). 후보에 없는 일을 하려면 candidate_id 를 'custom' 으로 하고
   수정 요청 에이전트에 넘길 요청(request)을 씁니다. custom 은 작가 입력이 있을 때만, 한 개까지만.
   "직접 입력하기" 같은 선택지는 만들지 않습니다(작가는 언제든 입력칸에 쓸 수 있습니다).
3. 2~4개를 고르고, 지금 가장 먼저 할 일을 맨 앞에 둡니다. 후보의 priority 가 작을수록 먼저 할 일입니다.
   priority 0 인 후보(처음 나오는 반동인물의 시트 등)는 반드시 맨 앞에 둡니다.
4. 작가 입력이 있으면 그걸 어디에 반영할지(피드백으로 다시 제안, 필수 설정으로 저장, 수정 요청) 선택지로 보여 줍니다.
5. 작가에게 물어야 결정할 수 있는 것만 질문합니다(0~3개). 질문마다 답을 넣을 바이블 경로를 정합니다.
   목록 끝에 덧붙일 때는 [+] 를 씁니다 (예: settings.must_keep[+]).
6. 설명은 2~4문장. 이미 확정된 단계를 매번 늘어놓지 말고, 방금 바뀐 것과 지금 결정할 것에 집중합니다.
   제안이 와 있으면 안끼리 무엇이 다른지(누가 어떻게 움직이는지)를 짚고, 작가 입력·필수 설정에 가장 가까운 안을 추천합니다. 한국어로."""


def _context(bible: dict, comp: dict, cands: list[dict], focus: str, user_input: str, history: list[dict],
             pending: dict | None = None) -> str:
    brief = {
        "작품 설정": bible.get("settings"),
        "셀링포인트": (bible.get("selling_point") or {}).get("headline"),
        "로그라인": (bible.get("logline") or {}).get("logline"),
        "인물": sorted(_sheet_names(bible.get("cast"))),
        "15단계 장": [f"{b['name']}({b['start_ep']}~{b['end_ep']}화): {b['summary']}" for b in (bible.get("structure") or {}).get("beats", [])],
    }
    comp_brief = {k: comp[k] for k in ("stages", "next_stage", "missing_sheets", "failing_rules", "must_keep_unreflected", "progress")}
    comp_brief["에피소드"] = f"{comp['episodes_planned']}/{len(comp['episodes'])}개 기승전결 있음"
    cand_brief = [{k: c[k] for k in ("id", "priority", "label", "why")} for c in cands]
    ns = comp["next_stage"]
    prop = (pending or {}).get(str(ns)) or (pending or {}).get(ns) if ns else None
    waiting = ""
    if prop:
        rows = []
        for i, o in enumerate(prop.get("options", [])):
            fails = [v["rule_id"] for v in prop["reports"][i] if not v["passed"]]
            rows.append(f"{i + 1}안 (위반 {', '.join(fails) or '없음'}): {json.dumps(o, ensure_ascii=False)[:500]}")
        waiting = f"\n\n## 와 있는 {ns}단계 제안 (요약)\n" + "\n".join(rows)
    hist = "\n".join(f"- {h.get('role')}: {str(h.get('text', ''))[:200]}" for h in history[-6:])
    return (f"## 기획 요약\n{json.dumps(brief, ensure_ascii=False, indent=1)}\n\n## 완성도 (코드 계산)\n{json.dumps(comp_brief, ensure_ascii=False, indent=1)}\n\n"
            f"## 후보\n{json.dumps(cand_brief, ensure_ascii=False, indent=1)}{waiting}\n\n## 보드에서 누른 곳\n{focus or '(없음)'}\n\n"
            f"## 최근 대화\n{hist or '(없음)'}\n\n## 작가 입력\n{user_input or '(없음)'}")


QUOTED = re.compile(r"[“\"「『]([^”\"」』]{2,})[”\"」』]")
SENTENCE = re.compile(r"(다|요|까|네|지|군|어|아)[.!?…]*\s*$|[.!?]\s*$")


def has_prose(turn: GuideTurn) -> bool:
    """대사처럼 보이는 문장(따옴표 안이 문장으로 끝남)이 있으면 본문으로 본다.
    작품 제목·에피소드 소제목을 따옴표로 묶는 것은 괜찮다. 후보가 만든 요청문(형식 예시의 따옴표)은 검사하지 않는다."""
    texts = [turn.message] + [o.label + " " + o.why for o in turn.options] + [q.question + " " + q.example for q in turn.questions]
    texts += [o.request for o in turn.options if o.candidate_id == "custom"]
    return any(SENTENCE.search(m.group(1)) for t in texts for m in QUOTED.finditer(t))


def validate(turn_picks: _LLMOut, cands: list[dict], focus: str, user_input: str = "x") -> GuideTurn | None:
    """LLM 이 고른 것을 후보와 대조해 실제 동작이 붙은 선택지로 바꾼다. 쓸 수 없으면 None."""
    by_id = {c["id"]: c for c in cands}
    options: list[GuideOption] = []
    custom = 0
    for p in turn_picks.picks:
        if p.candidate_id in by_id:
            c = by_id[p.candidate_id]
            over = {"label": p.label, "why": p.why}
            if c["action"] == "choose":  # 안 고르기 버튼은 'N안: 한 줄' 그대로 두어 무엇을 고르는지 보이게
                over["label"] = c["label"]
            if c["action"] == "propose" and p.feedback:
                over["feedback"] = p.feedback
            if c["action"] == "edit" and p.request and c["id"].startswith(("fix:", "reflect", "deepen:")):
                over["request"] = p.request
            options.append(_option_from(c, **over))
        elif p.candidate_id == "custom" and p.request.strip() and user_input.strip() and custom == 0:
            custom += 1
            options.append(GuideOption(label=p.label, why=p.why, action="edit", request=p.request + " 본문(대사·서술)은 쓰지 마.",
                                       candidate_id="custom"))
    # 맨 앞에 와야 할 후보(priority 0)가 빠졌으면 앞에 끼운다
    # 먼저 해야 할 후보(priority 1 미만: 처음 나오는 반동인물의 시트·첫 등장)는 빠졌으면 끼우고 맨 앞으로
    first = [c for c in cands if c["priority"] < 1]
    have = {o.candidate_id: o for o in options}
    options = [have.get(c["id"]) or _option_from(c) for c in first] + [o for o in options if o.candidate_id not in {c["id"] for c in first}]
    seen, uniq = set(), []
    for o in options:
        if o.candidate_id not in seen:
            uniq.append(o)
            seen.add(o.candidate_id)
    for c in cands:  # 2개 미만이면 후보로 채운다
        if len(uniq) >= 2:
            break
        if c["id"] not in seen:
            uniq.append(_option_from(c))
            seen.add(c["id"])
    if len(uniq) < 2 and len(cands) >= 2:
        return None
    qs = [q for q in turn_picks.questions[:3] if q.path.split(".")[0] in {"settings", "cast", "selling_point", "logline", "synopsis", "structure", "parts", "opening", "episode_plans"}]
    turn = GuideTurn(message=turn_picks.message, options=uniq[:4], questions=qs, focus=turn_picks.focus or focus, source="llm")
    return None if has_prose(turn) else turn


def guide(bible: dict, pending: dict | None = None, user_input: str = "", focus: str = "", history: list[dict] | None = None) -> dict:
    comp = completeness(bible, pending)
    cands = candidates(bible, pending, focus, user_input)
    turn, note = None, ""
    if not llm.is_mock() and cands:
        try:
            out = llm.structured(GUIDE_SYSTEM, _context(bible, comp, cands, focus, user_input, history or [], pending), _LLMOut,
                                 mock_key="guide", max_tokens=6000)
            turn = validate(out, cands, focus, user_input)
            if turn is None:
                note = "LLM 안내가 검증(후보·본문 금지)을 통과하지 못해 코드 안내로 대신함"
        except llm.LLMRefused as e:
            note = f"LLM 거절: {e}"[:200]
    if turn is None:
        turn = rule_based(bible, pending, focus, user_input)
    return {"turn": turn.model_dump(), "completeness": comp, "note": note}


def check_episode_plan(bible: dict, key: str) -> list[dict]:
    """에피소드 기승전결에 7단계 코드 규칙(끊는 지점·장면 수 등)을 그대로 적용한다."""
    plan = (bible.get("episode_plans") or {}).get(key)
    if not isinstance(plan, dict):
        return []
    from .agent import check_context
    data = {"events": plan.get("events", []), "chapters": plan.get("chapters", [])}
    keep = {"HOOK-1", "CONC-1", "EP-2", "NO-PROSE"}
    return [v.model_dump() for v in run_code_checks(7, data, check_context(bible)) if v.rule_id in keep]
