"""작법 규칙 카드와 코드로 확인하는 검사.

규칙 카드는 프롬프트에 녹이지 않고 따로 둔다. 그래야 어떤 규칙 때문에
제안이 고쳐졌는지가 결과에 남고, 규칙을 더하거나 빼기 쉽다.
check="code" 인 규칙은 이 파일의 함수가, check="llm" 인 규칙은 judge.py 가 판정한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from .schemas import BEAT_NAMES, RuleVerdict

NOTION = "노션 「웹소설 스토리 구조」"
SHEET = "캐릭터 시트 양식"
OPENING = "블로그 「도입부 설계」"
SERIAL = "웹소설 연재 관행 (클리프행어·사이다)"


@dataclass(frozen=True)
class RuleCard:
    id: str
    stages: tuple[int, ...]
    text: str
    check: str  # "code" | "llm"
    source: str
    severity: str = "fail"  # fail 이면 자동 재제안, warn 이면 작가에게 표시만


RULES: list[RuleCard] = [
    RuleCard("LOG-1", (2,), "로그라인에는 결말(결)이 없다. 상상할 여지를 남긴다", "llm", NOTION + " 1단계"),
    RuleCard("PLOT-1", (2,), "전체 줄거리는 기승전결을 결말까지 한 줄에 담는다", "llm", NOTION + " 1단계"),
    RuleCard("SYN-1", (4,), "시놉시스는 기·승·전·결 네 덩어리, 합쳐서 A4 10줄~1쪽 분량", "code", NOTION + " 2단계"),
    RuleCard("ACT-1", (5,), "5막은 발단·전개·위기·절정·결말 순서이고, 위기 = 1차 위기 해결 후 표면적 승리, 그리고 2차 위기", "llm", NOTION + " 3단계"),
    RuleCard("ACT-2", (5,), "5막 다섯 개가 정해진 순서대로 있다", "code", NOTION + " 3단계"),
    RuleCard("BEAT-1", (5,), "15단계 장이 모두 순서대로 있고, 회차 범위가 목표 분량에 비례한다 (300화 기준 환산)", "code", NOTION + " 4단계", "warn"),
    RuleCard("EP-1", (6, 7), "1세부파트 = 2에피소드 = 4사건 = 6화가 기본, 벗어나면 이유를 적는다", "code", NOTION + " 7~9단계", "warn"),
    RuleCard("EP-2", (7,), "에피소드 첫 두 화는 결이 아닌 지점에서 끊고, 에피소드 마지막 화(3화)는 결에서 끊는다", "code", NOTION + " 9단계", "warn"),
    RuleCard("SCENE-1", (7,), "한 화에 장면 2~4개, 6화 합계 16~18개", "code", NOTION + " 10단계", "warn"),
    RuleCard("OPEN-1", (7,), "1~3화 안에 불리한 상황 제시, 급격한 변화, 위기를 기회로 바꾸는 장면, 첫 보상이 있다", "llm", OPENING),
    RuleCard("CHR-1", (3,), "배경의 모든 사건은 내면 묘사(세상을 보는 태도, 자신을 보는 태도, 트라우마) 중 하나 이상의 원인이다", "code", SHEET),
    RuleCard("CHR-2", (3,), "컨셉 한줄은 정말 한 문장이다", "code", SHEET),
    RuleCard("CHR-3", (3,), "반동인물은 주인공과 양립할 수 없는 항목을 하나 이상 가지며, 대립형과 거울형 두 안이 있다", "llm", SHEET),
    RuleCard("LOCK-1", (3,), "작가가 쓰거나 잠근 칸은 바꾸지 않는다", "code", "프로젝트 원칙"),
    RuleCard("CONS-1", (4, 5, 6, 7), "앞 단계에서 정한 결정(셀링포인트, 로그라인, 인물, 시놉시스)과 모순되지 않는다", "llm", "프로젝트 원칙"),
    RuleCard("HOOK-1", (7,), "매 화의 끊는 지점은 이름 있는 인물이 등장하는 구체적 사건(누가 무엇을 하거나 무엇이 드러남)이다. '긴장감 고조', '궁금증 유발', '서막' 같은 막연한 말로 끊지 않는다", "code", SERIAL),
    RuleCard("CONC-1", (5, 6, 7), "장·에피소드·장면 요약은 누가 누구에게 무엇을 하는지 구체적으로 쓴다. 15단계 장과 에피소드 요약에는 이름 있는 인물이 나오고, '암투 속에서', '위기감', '거대한 판' 같은 막연한 말로 때우는 요약은 전체의 20%를 넘지 않는다", "code", SERIAL),
    RuleCard("PAY-1", (6, 7), "에피소드(3화)마다 끝에 구체적인 보상이나 사이다가 있다: 누가 무엇을 얻거나, 누가 어떻게 당하는지가 드러난다. 1~6화 안에 사이다가 두 번 이상 있다", "llm", SERIAL),
    RuleCard("ARC-1", (4, 5), "인물 설계의 성장 곡선(growth_arc)이 'A에서 B로' 바뀌는 인물(주인공·반동인물)은, 시놉시스의 앞부분 또는 15단계 장의 앞쪽(1~2막)에 A 상태로 움직이는 구체적 사건이 있고, 뒤쪽에 B로 돌아서는 계기 사건이 있다. 처음부터 B 상태로만 나오면(예: 충의 → 복수귀인데 첫 등장부터 복수귀) 실패", "llm", SHEET + " · 성장 곡선"),
    RuleCard("NO-PROSE", (1, 2, 3, 4, 5, 6, 7), "대사나 서술 문장(본문)을 쓰지 않는다. 장면은 한 줄 요약까지만", "code", "프로젝트 원칙"),
]
RULES_BY_ID = {r.id: r for r in RULES}

# 300화 기준 15단계 장의 시작 회차 (노션 글의 환산표)
BEAT_REF_START_300 = [1, 15, 1, 36, 36, 75, 90, 90, 165, 165, 225, 225, 255, 255, 300]


def rules_for(stage: int, check: str | None = None) -> list[RuleCard]:
    return [r for r in RULES if stage in r.stages and (check is None or r.check == check)]


# ------------------------------------------------------------------ helpers

def _v(rule_id: str, passed: bool, reason: str) -> RuleVerdict:
    return RuleVerdict(rule_id=rule_id, passed=passed, severity=RULES_BY_ID[rule_id].severity, reason=reason)


def _strings(obj: Any, path: str = ""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


# 기획 요약을 막연하게 만드는 말. 들어가도 되지만, 이것만으로 사건을 대신하면 안 된다.
VAGUE = ["긴장감", "위기감", "궁금증", "궁금하게", "호기심", "기대감", "기대하게", "서막", "본격적", "거대한 판", "암투 속",
         "음모 속", "혼란 속", "격랑", "전조", "기미", "모든 것을 잃", "새로운 위협", "운명의", "소용돌이"]
FACTION = re.compile(r"([가-힣]{2,3})\s?(?:세력|군(?=[이은을의과와에도]|\s|$))")  # "유비 세력", "조조군이"


def _vague(s: str) -> list[str]:
    return [w for w in VAGUE if w in s]


def _named(s: str, names: list[str]) -> bool:
    return any(n in s for n in names) or bool(FACTION.search(s))


def _vague_items(items: list[tuple[str, str]], names: list[str], need_name: bool) -> list[str]:
    """막연한 요약: 막연한 말이 있는데 이름 있는 인물이 없거나, (need_name 이면) 인물 이름이 아예 없다."""
    bad = []
    for label, s in items:
        named = _named(s, names)
        if (_vague(s) and not named) or (need_name and not named):
            bad.append(label)
    return bad


DIALOGUE = re.compile(r"[“”「」『』]|\"[^\"]{2,}\"")
SENTENCE_END = re.compile(r"[.!?。]|(다|요|까)\s*$")


# ------------------------------------------------------------------ code checks

def check_no_prose(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    problems = []
    for path, s in _strings(data):
        if path.endswith("speech_style"):
            continue
        if DIALOGUE.search(s):
            problems.append(f"{path}: 대사 인용부호가 있음")
    if stage == 7:
        for ch in data.get("chapters", []):
            for sc in ch.get("scenes", []):
                if len(sc.get("summary", "")) > 70:
                    problems.append(f"{ch['ep']}화 장면 {sc['no']}: 요약이 {len(sc['summary'])}자로 본문에 가까움")
    if problems:
        return [_v("NO-PROSE", False, "; ".join(problems[:5]))]
    return [_v("NO-PROSE", True, "본문 문장 없음")]


def check_synopsis(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    parts = [data.get(k, "").strip() for k in ("gi", "seung", "jeon", "gyeol")]
    empty = [n for n, p in zip("기승전결", parts) if not p]
    total = sum(len(p) for p in parts)
    if empty:
        return [_v("SYN-1", False, f"{', '.join(empty)} 덩어리가 비어 있음")]
    if not 250 <= total <= 1800:
        return [_v("SYN-1", False, f"분량 {total}자: A4 10줄~1쪽(약 250~1800자)을 벗어남")]
    return [_v("SYN-1", True, f"네 덩어리, {total}자")]


def check_structure(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    out = []
    acts = [a["name"] for a in data.get("acts", [])]
    want = ["발단", "전개", "위기", "절정", "결말"]
    out.append(_v("ACT-2", acts == want, "5막 순서 일치" if acts == want else f"막 순서가 {acts}"))

    n = ctx.get("target_episodes", 300)
    beats = data.get("beats", [])
    names = [b["name"] for b in beats]
    issues = []
    if names != BEAT_NAMES:
        missing = [b for b in BEAT_NAMES if b not in names]
        issues.append(f"빠졌거나 순서가 다른 장: {missing or names}")
    tol = max(3, round(n * 0.1))
    for b, ref in zip(beats, BEAT_REF_START_300):
        exp = max(1, round(ref * n / 300))
        if b["start_ep"] > b["end_ep"]:
            issues.append(f"{b['name']}: 시작 {b['start_ep']} > 끝 {b['end_ep']}")
        elif abs(b["start_ep"] - exp) > tol:
            issues.append(f"{b['name']}: {b['start_ep']}화 시작, 기준 약 {exp}화")
        if b["end_ep"] > n:
            issues.append(f"{b['name']}: 목표 {n}화를 넘김")
    out.append(_v("BEAT-1", not issues, "; ".join(issues[:5]) if issues else f"15장 모두 {n}화 비율에 맞음"))
    items = [(b["name"], b.get("summary", "") + " " + (b.get("antagonist_role") or "")) for b in beats]
    out.append(_concrete(items, ctx.get("names", []), "장"))
    return out


def _concrete(items: list[tuple[str, str]], names: list[str], unit: str, need_name: bool = True) -> RuleVerdict:
    bad = _vague_items(items, names, need_name)
    limit = len(items) * 0.2
    reason = (f"막연한 {unit} 요약 {len(bad)}/{len(items)}개 (20% 이하면 통과)"
              + (": " + ", ".join(bad[:6]) + " — 누가 누구에게 무엇을 하는지로 바꾸세요" if bad else ""))
    return _v("CONC-1", len(bad) <= limit, reason)


def check_parts(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    odd = []
    for p in data.get("parts", []):
        for sp in p.get("subparts", []):
            if len(sp.get("episodes", [])) != 2:
                odd.append(f"'{sp['title']}' 에피소드 {len(sp.get('episodes', []))}개")
    reason = "모든 세부파트가 에피소드 2개" if not odd else "기본 구성과 다름: " + "; ".join(odd[:4]) + " (의도라면 이유를 적어두세요)"
    items = [(f"{e.get('start_ep')}~{e.get('end_ep')}화 {e.get('subtitle', '')}", e.get("summary", ""))
             for p in data.get("parts", []) for sp in p.get("subparts", []) for e in sp.get("episodes", [])]
    return [_v("EP-1", not odd, reason), _concrete(items, ctx.get("names", []), "에피소드")]


def check_opening(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    out = []
    events, chapters = data.get("events", []), data.get("chapters", [])
    ok = len(events) == 4 and len(chapters) == 6
    out.append(_v("EP-1", ok, f"사건 {len(events)}개, {len(chapters)}화" + ("" if ok else " (기본은 사건 4개, 6화)")))

    cut = []
    for ch in chapters:
        last = ch["scenes"][-1]["stage"] if ch.get("scenes") else None
        pos = (ch["ep"] - 1) % 3  # 에피소드 안에서 몇 번째 화인지 (0,1,2)
        if pos in (0, 1) and last == "결":
            cut.append(f"{ch['ep']}화가 결에서 끊김 (다음 화로 끌고 갈 힘이 약함)")
        if pos == 2 and last != "결":
            cut.append(f"{ch['ep']}화(에피소드 끝)가 {last}에서 끊김")
    out.append(_v("EP-2", not cut, "; ".join(cut) if cut else "끊는 지점이 구조와 맞음"))

    counts = [len(ch.get("scenes", [])) for ch in chapters]
    bad = [f"{ch['ep']}화 {c}개" for ch, c in zip(chapters, counts) if not 2 <= c <= 4]
    total = sum(counts)
    ok = not bad and 16 <= total <= 18
    out.append(_v("SCENE-1", ok, f"장면 합계 {total}개" + (f"; {', '.join(bad)}" if bad else "")))

    names = ctx.get("names", [])
    weak = []
    for ch in chapters:
        c = ch.get("cut_point", "")
        why = []
        if not _named(c, names):
            why.append("이름 있는 인물 없음")
        if _vague(c) and not _named(c, names):
            why.append("막연한 말: " + ", ".join(_vague(c)))
        if why:
            weak.append(f"{ch['ep']}화({'; '.join(why)})")
    out.append(_v("HOOK-1", not weak, "모든 화가 구체적 사건에서 끊김" if not weak else "막연한 끊기: " + " / ".join(weak)))
    scenes = [(f"{ch['ep']}화 장면 {sc.get('no')}", sc.get("summary", "")) for ch in chapters for sc in ch.get("scenes", [])]
    out.append(_concrete(scenes, names, "장면", need_name=False))
    return out


def base_name(n: str | None) -> str:
    """'방통 사원' 처럼 이름 뒤에 자(字)가 붙어도 같은 인물로 본다."""
    return (n or "").split()[0] if n else ""


def _sheets(data: dict) -> list[dict]:
    return [data.get("protagonist", {}), *data.get("antagonists", []), *data.get("supporting", [])]


def check_cast(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    out, unlinked, long_concept = [], [], []
    for s in _sheets(data):
        for i, ev in enumerate(s.get("backstory", [])):
            if not ev.get("explains"):
                unlinked.append(f"{s.get('name')} 배경 {i + 1}")
        c = s.get("concept_line", "").strip()
        locked = {base_name(k): v for k, v in ctx.get("locked_characters", {}).items()}
        if "concept_line" in locked.get(base_name(s.get("name")), {}):
            continue  # 작가가 쓴 컨셉은 검사 대상이 아니다
        if len(SENTENCE_END.findall(c)) > 1 or len(c) > 45:
            long_concept.append(f"{s.get('name')} ({len(c)}자)")
    out.append(_v("CHR-1", not unlinked, "모든 배경이 내면과 연결됨" if not unlinked else "내면과 연결 안 된 배경: " + ", ".join(unlinked)))
    out.append(_v("CHR-2", not long_concept, "컨셉 한줄 모두 한 문장" if not long_concept else "한 문장이 아님: " + ", ".join(long_concept)))

    changed = []
    by_name = {base_name(s.get("name")): s for s in _sheets(data)}
    for name, fields in ctx.get("locked_characters", {}).items():
        sheet = by_name.get(base_name(name))
        if sheet is None:
            continue  # 이번 인물 설계에 등장하지 않는 인물은 검사하지 않는다
        for f, v in fields.items():
            if sheet.get(f) != v:
                changed.append(f"{name}.{f}")
    out.append(_v("LOCK-1", not changed, "작가가 쓴 칸 그대로" if not changed else "바뀐 칸: " + ", ".join(changed[:6])))
    return out


CODE_CHECKS: dict[int, list[Callable]] = {
    1: [check_no_prose],
    2: [check_no_prose],
    3: [check_cast, check_no_prose],
    4: [check_synopsis, check_no_prose],
    5: [check_structure, check_no_prose],
    6: [check_parts, check_no_prose],
    7: [check_opening, check_no_prose],
}


def run_code_checks(stage: int, data: dict, ctx: dict) -> list[RuleVerdict]:
    out: list[RuleVerdict] = []
    for fn in CODE_CHECKS.get(stage, []):
        out.extend(fn(stage, data, ctx))
    return out
