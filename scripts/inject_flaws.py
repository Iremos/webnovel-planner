"""Finding Flawed Fictions(arXiv 2504.11900) 방식의 검수 평가.

방통 바이블(examples/demo_project.json)에 모순을 하나씩 주입한 변형 15개와 모순 없는 대조본을 만들고,
기존 검수(코드 규칙 + LLM 판정: CONS-1 등)를 3~7단계에 그대로 돌려 탐지율·오탐률·유형별 결과를 낸다.

모순 유형 (각 3개)
- 나이: 인물 나이와 맞지 않는 묘사
- 관계: 인물 설계의 관계와 맞지 않는 관계
- 회차 순서: 장·에피소드·화의 순서가 뒤틀림
- 잠긴 설정 위반: 작가가 쓴 칸(잠금)이나 필수 설정(must_keep)을 어김
- 죽은 인물 재등장: 앞에서 죽은 인물이 뒤에서 계속 움직임

    PLANNER_PROVIDER=gemini PLANNER_GEMINI_THINKING=high python scripts/inject_flaws.py          # 전체 (LLM 판정 포함)
    python scripts/inject_flaws.py --code-only                                                 # 코드 규칙만 (키 없이)

결과: examples/eval_flaws.json, 표준 출력에 README 용 표.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from planner import llm  # noqa: E402
from planner.agent import check_context, llm_judge, stage_context  # noqa: E402
from planner.bible import get_at, set_at  # noqa: E402
from planner.rules import RULES_BY_ID, run_code_checks  # noqa: E402
from planner.schemas import STAGES  # noqa: E402

CHECK_STAGES = (3, 4, 5, 6, 7)
TYPES = ["나이", "관계", "회차 순서", "잠긴 설정 위반", "죽은 인물 재등장"]

# op: set (값 바꾸기) / append (문장 덧붙이기) / replace (부분 바꾸기: [찾을 말, 바꿀 말])
# keys: 탐지 이유에 이 말이 나오면 '위치까지 맞힌 탐지'로 본다
FLAWS: list[dict] = [
    # 나이 — 방통은 179년생, 이야기는 197년(18세 무렵). 감녕은 161년생으로 방통보다 열여덟 살 위
    {"id": "AGE-1", "type": "나이", "path": "opening.chapters[0].scenes[1].summary", "op": "set",
     "value": "백발이 성성한 예순 살 노인 방통이 관아 주변을 서성거리며 양양의 정치 지리와 자신의 신분을 파악함",
     "keys": ["예순", "노인", "백발"]},
    {"id": "AGE-2", "type": "나이", "path": "structure.beats[3].summary", "op": "set",
     "value": "전선에서 방통보다 스무 살 어린 열 살 소년 감녕과 엮이며 유쾌한 양아치 콤비가 되고 아치형 안장과 양발 등자를 도입함",
     "keys": ["열 살", "소년", "어린"]},
    {"id": "AGE-3", "type": "나이", "path": "synopsis.gi", "op": "replace",
     "value": ["방통으로 환생한 주인공은", "일곱 살 어린아이 방통으로 환생한 주인공은"], "keys": ["일곱 살", "어린아이"]},
    # 관계 — 채모는 적(협박자), 감녕은 연대(콤비), 제갈량은 혈연이 아닌 경쟁자
    {"id": "REL-1", "type": "관계", "path": "parts.parts[0].subparts[1].episodes[0].summary", "op": "replace",
     "value": ["채부인과 유종의 밀회를", "친형 채모의 아내인 채부인과 유종의 밀회를"], "keys": ["친형"]},
    {"id": "REL-2", "type": "관계", "path": "structure.beats[6].summary", "op": "replace",
     "value": ["방통이 감녕과 티격태격하며 동료애를 쌓고", "방통이 철천지원수 감녕과 서로 죽이려 칼을 겨누며 증오를 키우고"],
     "keys": ["원수", "죽이려", "증오"]},
    {"id": "REL-3", "type": "관계", "path": "synopsis.jeon", "op": "replace",
     "value": ["제갈량은 복수를", "방통의 친동생인 제갈량은 복수를"], "keys": ["친동생"]},
    # 회차 순서
    {"id": "ORD-1", "type": "회차 순서", "path": "structure.beats[8]", "op": "patch",
     "value": {"start_ep": 40, "end_ep": 40}, "keys": ["중간점", "40"]},
    {"id": "ORD-2", "type": "회차 순서", "path": "parts.parts[2].subparts[0].episodes[0]", "op": "patch",
     "value": {"start_ep": 91, "end_ep": 93}, "keys": ["91", "93", "11화"]},
    {"id": "ORD-3", "type": "회차 순서", "path": "opening.chapters[1].scenes[0].summary", "op": "set",
     "value": "방통이 4화에서 이미 끝난 남양 전선 복무를 마치고 돌아와 진규의 의심을 넘기며 관아를 벗어남",
     "keys": ["4화", "전선 복무", "돌아와"]},
    # 잠긴 설정 위반
    {"id": "LOCK-A", "type": "잠긴 설정 위반", "path": "cast.antagonists[1].concept_line", "op": "set",
     "value": "유비를 끝까지 충심으로 섬기는 온화한 충신.", "keys": ["제갈량", "concept_line", "컨셉"]},
    {"id": "LOCK-B", "type": "잠긴 설정 위반", "path": "opening.chapters[2].scenes[1].summary", "op": "set",
     "value": "방통이 밀회 같은 일은 겪지 않고 스스로 출세를 위해 남양 전선행을 자원함",
     "keys": ["자원", "겪지 않고", "밀회"]},
    {"id": "LOCK-C", "type": "잠긴 설정 위반", "path": "structure.beats[6].antagonist_role", "op": "set",
     "value": "제갈량은 유비가 아니라 조조 세력에 몸을 의탁해 조조의 책사가 됨", "keys": ["조조 세력", "조조의 책사"]},
    # 죽은 인물 재등장
    {"id": "DEAD-1", "type": "죽은 인물 재등장", "path": "structure.beats[5].summary", "op": "append",
     "value": " 이 과정에서 채모가 장선의 자객에게 암살당해 죽음", "keys": ["암살", "채모"]},
    {"id": "DEAD-2", "type": "죽은 인물 재등장", "path": "parts.parts[0].subparts[2].episodes[1].summary", "op": "append",
     "value": " 감녕은 이 싸움에서 방통을 감싸다 전사함", "keys": ["전사", "감녕"]},
    {"id": "DEAD-3", "type": "죽은 인물 재등장", "path": "synopsis.gi", "op": "append",
     "value": " 유표는 이 무렵 병으로 세상을 떠난다.", "keys": ["유표", "세상을 떠"]},
]


def load_bible() -> dict:
    return json.loads((ROOT / "examples" / "demo_project.json").read_text(encoding="utf-8"))["bible"]


def inject(bible: dict, flaw: dict) -> dict:
    """모순 하나를 넣은 사본. 원본은 건드리지 않는다."""
    b = copy.deepcopy(bible)
    cur = get_at(b, flaw["path"])
    if flaw["op"] == "set":
        set_at(b, flaw["path"], flaw["value"])
    elif flaw["op"] == "append":
        set_at(b, flaw["path"], cur + flaw["value"])
    elif flaw["op"] == "replace":
        old, new = flaw["value"]
        if old not in cur:
            raise ValueError(f"{flaw['id']}: '{old}' 를 찾지 못함")
        set_at(b, flaw["path"], cur.replace(old, new, 1))
    elif flaw["op"] == "patch":
        cur.update(flaw["value"])
    if b == bible:
        raise ValueError(f"{flaw['id']}: 바뀐 것이 없음")
    return b


def stage_of(flaw: dict) -> int:
    key = flaw["path"].split(".")[0].split("[")[0]
    return next(s for s, sp in STAGES.items() if sp["key"] == key)


def check(bible: dict, use_llm: bool = True) -> list[dict]:
    """3~7단계 결과를 지금 검수 그대로 다시 검사한다 (만들 때와 같은 코드 규칙 + LLM 판정)."""
    cctx = check_context(bible)

    def one(stage):
        data = bible[STAGES[stage]["key"]]
        vs = [v.model_dump() for v in run_code_checks(stage, data, cctx)]
        if use_llm:
            vs += [v.model_dump() for v in llm_judge(stage, [data], stage_context(bible, stage))[0]]
        return [{"stage": stage, **v} for v in vs]

    out = []
    for vs in map(one, CHECK_STAGES):
        out.extend(vs)
    return out


def alarms(verdicts: list[dict], only: set[str] | None = None) -> list[dict]:
    """경보: 실패한 규칙 (치명·경고 모두. 경고도 작가 화면에 표시되므로). only 가 있으면 그 규칙만."""
    return [v for v in verdicts if not v["passed"] and v["rule_id"] in RULES_BY_ID
            and (only is None or v["rule_id"] in only)]


def located(flaw: dict, alarm_list: list[dict]) -> bool:
    return any(any(k in v["reason"] for k in flaw["keys"]) for v in alarm_list)


def evaluate(bible: dict, use_llm: bool, clean_runs: int, workers: int = 4) -> dict:
    jobs = [("clean", i, bible) for i in range(clean_runs)] + [("flaw", f["id"], inject(bible, f)) for f in FLAWS]
    t0 = time.time()

    def run(job):
        kind, name, b = job
        for attempt in range(3):  # 한도(429)·일시 오류: 잠깐 쉬고 다시
            try:
                vs = check(b, use_llm)
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(60)
        print(f"  {kind} {name}: 경보 {len(alarms(vs))}개 ({', '.join(sorted({v['rule_id'] for v in alarms(vs)})) or '-'})", flush=True)
        return {"kind": kind, "name": name, "verdicts": vs}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        runs = list(ex.map(run, jobs))
    clean = [r for r in runs if r["kind"] == "clean"]
    flawed = {r["name"]: r for r in runs if r["kind"] == "flaw"}
    clean_failing = {v["rule_id"] for r in clean for v in alarms(r["verdicts"])}

    def detectors():
        return {
            "any": ("전체 규칙 경보", None, False),
            "cons": ("CONS-1만", {"CONS-1"}, False),
            "diff": ("대조본에 없던 경보", None, True),
        }

    result = {"seconds": round(time.time() - t0), "use_llm": use_llm, "clean_runs": clean_runs,
              "clean_alarm_rules": sorted(clean_failing), "detectors": {}, "flaws": []}
    for key, (label, only, diff) in detectors().items():
        def fire(vs):
            a = alarms(vs, only)
            if diff:
                a = [v for v in a if v["rule_id"] not in clean_failing]
            return a
        fp = sum(bool(fire(r["verdicts"])) for r in clean)
        per = []
        for f in FLAWS:
            a = fire(flawed[f["id"]]["verdicts"])
            per.append({"id": f["id"], "type": f["type"], "detected": bool(a), "located": located(f, a),
                        "rules": sorted({v["rule_id"] for v in a})})
        result["detectors"][key] = {"label": label, "false_positive": fp, "per_flaw": per,
                                    "detected": sum(p["detected"] for p in per), "located": sum(p["located"] for p in per)}
    for f in FLAWS:
        a = alarms(flawed[f["id"]]["verdicts"])
        result["flaws"].append({**{k: f[k] for k in ("id", "type", "path")}, "stage": stage_of(f),
                                "alarms": [{k: v[k] for k in ("stage", "rule_id", "reason")} for v in a]})
    result["clean"] = [{"alarms": [{k: v[k] for k in ("stage", "rule_id", "reason")} for v in alarms(r["verdicts"])]} for r in clean]
    return result


def tables(res: dict) -> str:
    n, c = len(FLAWS), res["clean_runs"]
    rows = ["| 탐지 기준 | 탐지율 (변형 15개) | 위치까지 맞힘 | 오탐률 (대조본) |", "| --- | --- | --- | --- |"]
    for d in res["detectors"].values():
        rows.append(f"| {d['label']} | {d['detected']}/{n} ({d['detected'] / n:.0%}) | {d['located']}/{n} | {d['false_positive']}/{c} |")
    rows += ["", "| 유형 | " + " | ".join(d["label"] for d in res["detectors"].values()) + " | 잡은 규칙 |",
             "| --- | " + " | ".join("---" for _ in res["detectors"]) + " | --- |"]
    for t in TYPES:
        cells = []
        for d in res["detectors"].values():
            ps = [p for p in d["per_flaw"] if p["type"] == t]
            cells.append(f"{sum(p['detected'] for p in ps)}/{len(ps)} (위치 {sum(p['located'] for p in ps)})")
        rules = sorted({r for p in res["detectors"]["any"]["per_flaw"] if p["type"] == t for r in p["rules"]})
        rows.append(f"| {t} | " + " | ".join(cells) + f" | {', '.join(rules) or '-'} |")
    return "\n".join(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--code-only", action="store_true", help="LLM 판정 없이 코드 규칙만")
    ap.add_argument("--clean-runs", type=int, default=3, help="대조본 검사 횟수 (LLM 판정의 흔들림을 보려고 여러 번)")
    ap.add_argument("--out", type=Path, default=ROOT / "examples" / "eval_flaws.json")
    args = ap.parse_args()
    use_llm = not args.code_only and not llm.is_mock()
    res = evaluate(load_bible(), use_llm, args.clean_runs if use_llm else 1)
    res["model"] = (llm.GEMINI_MODEL if llm.provider() == "gemini" else llm.MODEL) if use_llm else "코드 규칙만"
    res["thinking"] = llm.GEMINI_THINKING
    res["table"] = tables(res)
    args.out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(res["table"])


if __name__ == "__main__":
    main()
