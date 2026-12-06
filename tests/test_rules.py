from planner.bible import Store, is_locked, LockedError
from planner.rules import run_code_checks
from planner.schemas import BEAT_NAMES
import pytest


def v(verdicts, rid):
    return next(x for x in verdicts if x.rule_id == rid)


def test_no_prose_catches_dialogue():
    out = run_code_checks(1, {"options": [{"headline": "“너는 이미 죽어 있다”"}]}, {})
    assert not v(out, "NO-PROSE").passed


def test_synopsis_length():
    short = {"gi": "a", "seung": "b", "jeon": "c", "gyeol": "d"}
    assert not v(run_code_checks(4, short, {}), "SYN-1").passed
    ok = {k: "가" * 120 for k in ("gi", "seung", "jeon", "gyeol")}
    assert v(run_code_checks(4, ok, {}), "SYN-1").passed


def _beats(n):
    ref = [1, 15, 1, 36, 36, 75, 90, 90, 165, 165, 225, 225, 255, 255, 300]
    return [{"name": name, "summary": "", "start_ep": round(r * n / 300) or 1, "end_ep": round(r * n / 300) or 1}
            for name, r in zip(BEAT_NAMES, ref)]


def test_beats_scale_to_target():
    acts = [{"name": a, "summary": ""} for a in ["발단", "전개", "위기", "절정", "결말"]]
    good = {"acts": acts, "beats": _beats(150)}
    assert v(run_code_checks(5, good, {"target_episodes": 150}), "BEAT-1").passed
    bad = {"acts": acts, "beats": _beats(300)}
    assert not v(run_code_checks(5, bad, {"target_episodes": 150}), "BEAT-1").passed


def _opening(last_stages):
    chapters = []
    no = 1
    for ep, last in enumerate(last_stages, 1):
        chapters.append({"ep": ep, "cut_point": "", "scenes": [
            {"no": no, "event_no": 1, "stage": "기", "summary": "짧은 요약"},
            {"no": no + 1, "event_no": 1, "stage": "승", "summary": "짧은 요약"},
            {"no": no + 2, "event_no": 1, "stage": last, "summary": "짧은 요약"}]})
        no += 3
    return {"subpart_title": "", "why": "", "events": [{"no": i, "summary": "", "role_in_subpart": "기"} for i in range(4)],
            "chapters": chapters}


def test_cut_points():
    good = _opening(["전", "승", "결", "전", "승", "결"])
    assert v(run_code_checks(7, good, {}), "EP-2").passed
    bad = _opening(["결", "승", "전", "전", "승", "결"])
    assert not v(run_code_checks(7, bad, {}), "EP-2").passed


def _sheet(name, **kw):
    base = {"name": name, "concept_line": "깍쟁이 도둑고양이", "backstory": [{"event": "x", "explains": ["trauma"]}]}
    base.update(kw)
    return base


def test_backstory_must_explain_inner():
    cast = {"protagonist": _sheet("방통", backstory=[{"event": "낙선", "explains": []}]), "antagonists": [], "supporting": []}
    assert not v(run_code_checks(3, cast, {}), "CHR-1").passed


def test_locked_author_fields():
    cast = {"protagonist": _sheet("방통", gender="여성"), "antagonists": [], "supporting": []}
    out = run_code_checks(3, cast, {"locked_characters": {"방통": {"gender": "남성"}}})
    assert not v(out, "LOCK-1").passed
    # 작가가 쓴 긴 컨셉은 CHR-2 에서 제외
    cast = {"protagonist": _sheet("방통", concept_line="연환계의 달인. 혀로 승부보는 타입."), "antagonists": [], "supporting": []}
    out = run_code_checks(3, cast, {"locked_characters": {"방통": {"concept_line": "연환계의 달인. 혀로 승부보는 타입."}}})
    assert v(out, "CHR-2").passed


def test_agent_cannot_write_locked(tmp_path):
    s = Store(tmp_path / "t.db")
    pid = s.create({"title": "t"})
    s.author_set(pid, "cast", {"protagonist": {"inner": {"trauma": "작가 값"}}}, lock=False)
    s.set_lock(pid, "cast.protagonist.inner.trauma", True)
    with pytest.raises(LockedError):
        s.agent_set(pid, "cast.protagonist.inner", {"trauma": "바꿈"}, "test")
    s.agent_set(pid, "cast.protagonist.name", "방통", "ok")
    assert s.load(pid)["cast"]["protagonist"]["name"] == "방통"
    assert is_locked(["a.b"], "a.b[0].c") and not is_locked(["a.b"], "a.c")


def test_commit_keeps_locked_values(tmp_path):
    s = Store(tmp_path / "t.db")
    pid = s.create({"title": "t"})
    s.author_set(pid, "synopsis", {"gi": "작가가 쓴 기", "seung": "", "jeon": "", "gyeol": ""}, lock=False)
    s.set_lock(pid, "synopsis.gi", True)
    b = s.commit_stage(pid, "synopsis", {"gi": "새 기", "seung": "s", "jeon": "j", "gyeol": "g"}, {}, [], "확정")
    assert b["synopsis"]["gi"] == "작가가 쓴 기" and b["synopsis"]["seung"] == "s"


def test_parse_sheet_keeps_author_text():
    from planner.importer import parse_sheets
    text = "캐릭터시트 : 방통\n이   름\n방통 사원\n성   별\n남성\n컨셉 한줄 요약\n연환계의 달인. 혀로 승부보는 타입.\n내면 묘사\n트 라 우 마\n사회관계의 특징\n채모에게 협박당함."
    [c] = parse_sheets(text)
    assert c["name"] == "방통 사원" and c["concept_line"] == "연환계의 달인. 혀로 승부보는 타입."
    assert c["social_relations"] == "채모에게 협박당함." and "trauma" not in c


def test_locked_match_by_base_name():
    cast = {"protagonist": _sheet("방통", gender="여성"), "antagonists": [], "supporting": []}
    out = run_code_checks(3, cast, {"locked_characters": {"방통 사원": {"gender": "남성"}}})
    assert not v(out, "LOCK-1").passed
