"""단계 실행기: 제안 → 규칙 검수 → (실패 시) 이유를 붙여 재제안 → 작가에게 넘김.

단계 순서는 코드가 쥐고 있다. 그래야 작가 확인 지점과 검수를 빠짐없이 지킬 수 있다.
"""
from __future__ import annotations

import copy
import json
import os
from typing import Any

from pydantic import BaseModel, Field

from . import llm
from .bible import get_at, parse_path, set_at
from .rules import RULES_BY_ID, base_name, rules_for, run_code_checks
from .schemas import STAGES, VS_POOL, CastPlan, CharacterSheet, RuleVerdict

MAX_REVISIONS = 2

SYSTEM = """당신은 웹소설 기획 편집자입니다. 작가의 기획을 돕되, 작품의 주인은 작가입니다.

원칙
1. 본문을 쓰지 않습니다. 대사, 서술 문장, 묘사 문단을 쓰지 않고 기획 문서(설정, 요약, 구조)만 씁니다. 장면은 한 줄 요약까지만 씁니다.
2. 모든 제안에 근거(why)를 답니다. 작가의 자료나 앞 단계 결정의 어느 부분에서 나왔는지 구체적으로 씁니다.
3. 작가가 이미 쓴 설정과 잠근 칸은 바꾸지 않고 그대로 따릅니다. 비어 있는 부분만 제안합니다.
4. 작가 자료에 있는 확정 설정(facts)과 모순되는 제안을 하지 않습니다.
5. 작가가 이전에 고른 안과 버린 안, 남긴 피드백을 참고해 취향에 맞춥니다.
6. 아래 '작법 규칙'을 지킵니다. 이 규칙은 이후 검수에서 하나씩 확인됩니다.
7. 한국어로 씁니다. 웹소설 독자와 플랫폼 관행에 맞는 용어를 씁니다."""

STAGE_GUIDE = {
    1: "셀링포인트 3안을 제안하세요. 세 안은 서로 다른 방향(예: 정치 두뇌전 중심, 사이다 복수 중심, 역사 비틀기 중심)이어야 합니다.",
    2: "선택된 셀링포인트를 바탕으로 로그라인과 전체 줄거리 3안을 제안하세요. 로그라인은 결말을 숨기고, 전체 줄거리는 결말까지 한 줄로 씁니다.",
    3: ("인물을 설계하세요. 주인공 시트 1장, 반동인물 2안(대립형 1장, 거울형 1장), 핵심 조연 1~2장, 관계표를 만듭니다. "
        "주인공은 셀링포인트가 약속하는 쾌감에서 거꾸로 결핍(트라우마)을 정하고, 그 결핍을 만든 배경 사건을 정하세요. "
        "배경의 모든 사건은 explains 에 원인이 되는 내면 항목을 적어야 합니다. "
        "작가가 이미 쓴 캐릭터는 작가가 쓴 칸을 글자 그대로 옮기고 빈칸만 채우세요."),
    4: "선택된 로그라인·전체 줄거리·인물을 바탕으로 기승전결 시놉시스를 쓰세요. 출판사·플랫폼에 보내는 작품 기획서용이며 합쳐서 A4 10줄~1쪽 분량입니다.",
    5: ("시놉시스를 5막과 15단계 장으로 펼치세요. 기=발단, 승=전개+위기, 전=절정, 결=결말로 연결됩니다. "
        "15단계 장은 오프닝 이미지, 주제 명시, 설정, 기폭제, 토론, 2막 진입, B스토리, 재미와 놀이, 중간점, 악당이 다가오다, 절망의 순간, 영혼의 어두운 밤, 3막 진입, 피날레, 마지막 이미지 순서입니다. "
        "회차 범위는 300화 기준(오프닝 1~3, 주제 15, 설정 1~30, 기폭제 36, 토론 36~75, 2막 진입 75, B스토리 90, 재미와 놀이 90~165, 중간점 165, 악당이 다가오다 165~225, 절망의 순간 225, 영혼의 어두운 밤 225~255, 3막 진입 255, 피날레 255~300, 마지막 이미지 300)을 목표 회차에 비례해 환산하세요. "
        "반동인물이 각 장에서 하는 일을 적으세요."),
    6: ("15단계 장을 파트(스토리 진행의 대단위) → 세부파트(중단위) → 에피소드(연재 소제목)로 나누세요. "
        "기본은 에피소드 1개 = 3화, 에피소드 2개 = 세부파트 1개(6화)입니다. 에피소드1은 에피소드2의 도화선이 되는 사전 스토리입니다. "
        "분량 전체를 덮되, 앞쪽 파트는 세부파트까지 자세히, 뒤쪽 파트는 개요만 써도 됩니다."),
    7: ("첫 세부파트(1~6화)를 사건 4개와 화별 장면으로 짜세요. 사건 4개가 세부파트의 기·승·전·결을 맡고, 각 사건은 다시 기승전결 장면으로 나뉩니다. "
        "한 화에 장면 2~4개, 합계 16~18개. 기승전결을 화에 어긋나게 걸쳐 배치해서(예: 1화 기승전 / 2화 결기 ...) 1~2화는 결이 아닌 지점에서 끊고, 3화와 6화는 결에서 끊습니다. "
        "도입부 원칙: 일상은 짧게, 소명은 즉시. 불리한 상황 → 급격한 변화 → 위기를 기회로 → 보상과 기대감. "
        "작가가 이미 써둔 원고가 있다면 그 전개를 존중해 배치하세요."),
}


def _dump(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, indent=1)


def stage_context(bible: dict, stage: int) -> dict:
    """앞 단계 결정만 골라서 넘긴다 (메모리 읽기)."""
    ctx: dict[str, Any] = {"작품 설정": bible["settings"]}
    if bible.get("imported"):
        imp = bible["imported"]
        ctx["작가 자료에서 가져온 확정 설정"] = imp.get("facts", [])
        ctx["작가가 쓴 캐릭터 시트"] = imp.get("characters", [])
        ctx["아직 정해지지 않은 것"] = imp.get("open_questions", [])
    for s in range(1, stage):
        key = STAGES[s]["key"]
        if bible.get(key) is not None:
            ctx[f"{s}단계 {STAGES[s]['name']} (확정)"] = bible[key]
    locked = {l: _safe_get(bible, l) for l in bible.get("locks", []) if parse_path(l)[0] == STAGES[stage]["key"]}
    if locked:
        ctx["이 단계에서 작가가 잠근 칸 (그대로 유지)"] = locked
    if bible.get("author_memory"):
        ctx["작가 취향 기록"] = bible["author_memory"][-8:]
    return ctx


def _safe_get(doc, path):
    try:
        return get_at(doc, path)
    except (KeyError, IndexError, TypeError):
        return None


def locked_characters(bible: dict) -> dict[str, dict]:
    """가져온 캐릭터 시트에서 작가가 쓴 칸 = 잠긴 칸."""
    fields = set(CharacterSheet.model_fields) & {"gender", "age_outer", "appearance", "personality", "concept_line", "social_relations"}
    out = {}
    for c in (bible.get("imported") or {}).get("characters", []):
        vals = {f: c[f] for f in fields if c.get(f)}
        if vals:
            out[c["name"]] = vals
    return out


def known_names(bible: dict) -> list[str]:
    """작가 시트·인물 설계에 나온 인물 이름 (CONC-1·HOOK-1 이 '이름 있는 인물'을 찾을 때 쓴다)."""
    raw = [c.get("name", "") for c in (bible.get("imported") or {}).get("characters", [])]
    cast = bible.get("cast") or {}
    raw += [s.get("name", "") for s in [cast.get("protagonist") or {}, *cast.get("antagonists", []), *cast.get("supporting", [])]]
    out = set()
    for n in raw:
        for part in n.split():
            if len(part) >= 2:
                out.add(part)
    return sorted(out)


def check_context(bible: dict) -> dict:
    return {"target_episodes": bible["settings"].get("target_episodes", 300),
            "locked_characters": locked_characters(bible), "names": known_names(bible)}


# ------------------------------------------------------------------ LLM 판정

class OptionVerdicts(BaseModel):
    option_index: int = Field(description="0부터 시작하는 안 번호. 안이 하나면 0")
    verdicts: list[RuleVerdict]


class JudgeOut(BaseModel):
    results: list[OptionVerdicts]


JUDGE_SYSTEM = """당신은 웹소설 기획 검수자입니다. 제안을 만든 사람과 다른, 엄격한 검수자입니다.
주어진 규칙 하나하나에 대해 통과(passed=true) 여부와 이유를 한국어 한두 문장으로 씁니다.
이유에는 문제가 되는 부분을 구체적으로 인용하고, 실패면 어떻게 고치면 되는지 씁니다.
규칙에 없는 기준으로 판정하지 않습니다. 애매하면 통과로 보고 이유에 주의점을 남깁니다."""


def llm_judge(stage: int, options: list[dict], context: dict) -> list[list[RuleVerdict]]:
    cards = rules_for(stage, "llm")
    if not cards:
        return [[] for _ in options]
    if llm.is_mock() and not (llm.MOCK_DIR / f"judge_{stage}.json").exists():
        return [[] for _ in options]  # 목 모드에 저장된 판정이 없으면 코드 규칙만으로 검수
    user = (f"## 규칙\n" + "\n".join(f"- {c.id}: {c.text}" for c in cards)
            + f"\n\n## 앞 단계까지의 결정\n{_dump(context)}"
            + f"\n\n## 검수할 제안 ({len(options)}안)\n{_dump(options)}"
            + "\n\n각 안마다 위 규칙 전부에 대해 판정하세요.")
    out = llm.structured(JUDGE_SYSTEM, user, JudgeOut, mock_key=f"judge_{stage}", max_tokens=16000)
    res: list[list[RuleVerdict]] = [[] for _ in options]
    for r in out.results:
        if 0 <= r.option_index < len(options):
            for v in r.verdicts:
                if v.rule_id in RULES_BY_ID:
                    v.severity = RULES_BY_ID[v.rule_id].severity
                    res[r.option_index].append(v)
    return res


# ------------------------------------------------------------------ 제안

def _options_of(stage: int, result: BaseModel) -> list[dict]:
    data = result.model_dump()
    return data["options"] if STAGES[stage]["multi"] else [data]


def _restore_locks(stage: int, option: dict, bible: dict) -> list[str]:
    """잠긴 칸을 작가 값으로 되돌리고, 되돌린 경로를 돌려준다."""
    key = STAGES[stage]["key"]
    fixed = []
    wrapper = {key: option}
    for lock in bible.get("locks", []):
        if parse_path(lock)[0] != key:
            continue
        want = _safe_get(bible, lock)
        if want is not None and _safe_get(wrapper, lock) != want:
            try:
                set_at(wrapper, lock, copy.deepcopy(want))
                fixed.append(lock)
            except (KeyError, IndexError, TypeError):
                pass
    if stage == 3:
        sheets = [option["protagonist"], *option["antagonists"], *option["supporting"]]
        by_name = {base_name(s["name"]): s for s in sheets}
        for name, fields in locked_characters(bible).items():
            sheet = by_name.get(base_name(name))
            if sheet is not None:
                for f, v in fields.items():
                    if sheet.get(f) != v:
                        sheet[f] = v
                        fixed.append(f"{name}.{f}")
    return fixed


# ------------------------------------------------------------------ Verbalized Sampling

VS_GUIDE = (f"[Verbalized Sampling] 이번에는 3안 대신 후보 {VS_POOL}개를 만드세요. 이 아이디어에서 나올 수 있는 응답의 분포 전체에서 뽑고, "
            "각 후보의 prob 칸에 그 안이 나올 확률(0~1)을 적어 합이 1이 되게 하세요. 가장 흔한 안만이 아니라 확률이 낮은 꼬리 쪽 안도 넣고, "
            "후보끼리 방향(갈등 축, 판타지, 장르 문법)이 겹치지 않게 하세요. 확률이 낮아도 작가 아이디어와 필수 설정, 작법 규칙은 지켜야 합니다.")


def vs_enabled(stage: int, vs: bool | None = None) -> bool:
    """1·2단계에서만, 옵션(vs 인자 또는 PLANNER_VS=1)이 켜져 있을 때. 목 모드에서는 끈다."""
    on = vs if vs is not None else os.environ.get("PLANNER_VS") == "1"
    return bool(on) and "vs_schema" in STAGES[stage] and not llm.is_mock()


def pick_tail(options: list[dict], reports: list[list[dict]], k: int = 3) -> list[int]:
    """규칙(치명)을 통과한 후보 가운데 prob 이 낮은 꼬리부터 k개. 모자라면 실패가 적은 후보로 채운다."""
    def fails(i):
        return sum(1 for v in reports[i] if not v["passed"] and v["severity"] == "fail")
    order = sorted(range(len(options)), key=lambda i: (fails(i) > 0, fails(i), options[i].get("prob") or 0.0))
    return order[:k]


def propose(bible: dict, stage: int, feedback: str = "", vs: bool | None = None) -> dict:
    """한 단계의 제안을 만들고 검수한다. 실패하면 최대 2번 고쳐서 다시 낸다.
    vs 가 켜지면(1·2단계) 후보 5개를 확률과 함께 받아 모두 검수하고, 통과한 것 중 확률이 낮은 3안을 고른다."""
    spec = STAGES[stage]
    context = stage_context(bible, stage)
    cards = rules_for(stage)
    cctx = check_context(bible)
    use_vs = vs_enabled(stage, vs)
    schema = spec["vs_schema"] if use_vs else spec["schema"]

    base = (f"## 이번 단계: {stage}단계 {spec['name']}\n{STAGE_GUIDE[stage]}" + (f"\n{VS_GUIDE}" if use_vs else "") + "\n\n"
            f"## 작법 규칙\n" + "\n".join(f"- {c.id}: {c.text}" for c in cards)
            + f"\n\n## 지금까지의 기획 (스토리 바이블)\n{_dump(context)}")
    if feedback:
        base += f"\n\n## 작가 피드백 (가장 우선)\n{feedback}"

    attempts = []
    prompt = base
    for attempt in range(MAX_REVISIONS + 1):
        result = llm.structured(SYSTEM, prompt, schema, mock_key=f"stage_{stage}")
        options = _options_of(stage, result)
        judged = llm_judge(stage, options, context)
        reports = []
        for opt, jv in zip(options, judged):
            verdicts = run_code_checks(stage, opt, cctx) + jv
            reports.append([v.model_dump() for v in verdicts])
        pool = None
        if use_vs:
            pool = {"options": options, "reports": reports, "chosen": pick_tail(options, reports)}
            options = [options[i] for i in pool["chosen"]]
            reports = [reports[i] for i in pool["chosen"]]
        attempts.append({"options": options, "reports": reports, "pool": pool})
        # 치명(fail) 규칙과, 코드로 확인되는 구조 경고(EP-2, SCENE-1 등)는 재제안으로 고친다.
        # LOCK-1 은 재제안 대신 작가 값으로 자동 복원한다.
        failures = [(i, v) for i, rep in enumerate(reports) for v in rep
                    if not v["passed"] and v["rule_id"] != "LOCK-1"
                    and (v["severity"] == "fail" or RULES_BY_ID[v["rule_id"]].check == "code")]
        if not failures or llm.is_mock():
            break
        fix = "\n".join(f"- {('안 ' + str(i + 1) + ': ') if spec['multi'] else ''}{v['rule_id']} 실패: {v['reason']}"
                        for i, v in failures)
        prompt = (base + f"\n\n## 직전 제안{' (고른 3안)' if use_vs else ''}\n{_dump(options)}\n\n## 검수에서 실패한 규칙 (반드시 고칠 것)\n{fix}"
                  "\n\n실패한 부분만 고치고 나머지 좋은 부분은 유지해서 다시 제안하세요.")

    final = attempts[-1]
    restored = [_restore_locks(stage, opt, bible) for opt in final["options"]]
    for rep, fixed in zip(final["reports"], restored):
        if fixed:
            for v in rep:
                if v["rule_id"] == "LOCK-1":
                    v["reason"] += f" → 작가 값으로 자동 복원: {', '.join(fixed[:6])}"
    return {
        "stage": stage,
        "name": spec["name"],
        "multi": spec["multi"],
        "options": final["options"],
        "reports": final["reports"],
        "first_reports": attempts[0]["reports"],
        "revisions": len(attempts) - 1,
        "feedback": feedback,
        "vs": final["pool"] is not None,
        "vs_pool": final["pool"],
    }


def summarize_for_memory(stage: int, proposal: dict, chosen: int) -> dict:
    """작가 취향 메모리: 고른 안과 버린 안의 요지만 남긴다."""
    def gist(o: dict) -> str:
        for k in ("headline", "logline"):
            if k in o:
                return o[k]
        return ""
    entry = {"stage": stage, "feedback": proposal.get("feedback", "")}
    if proposal["multi"]:
        entry["chosen"] = gist(proposal["options"][chosen])
        entry["rejected"] = [gist(o) for i, o in enumerate(proposal["options"]) if i != chosen]
    else:
        entry["chosen"] = "승인"
        if stage == 3:
            ants = proposal["options"][0]["antagonists"]
            entry["note"] = "반동인물 후보: " + ", ".join(f"{a['name']}({a['archetype']})" for a in ants)
    return entry
