"""안내 에이전트(planner/guide.py)와 대화형 데모 엔드포인트 테스트. 키 없이 돈다."""
import copy
import json
from pathlib import Path

import pytest

from planner import guide as g
from planner.bible import Store, empty_bible, set_at, resolve_append

ROOT = Path(__file__).resolve().parent.parent
DEMO = json.loads((ROOT / "examples" / "demo_project.json").read_text(encoding="utf-8"))


def demo_bible():
    return copy.deepcopy(DEMO["bible"])


def fresh():
    return empty_bible({"title": "가제", "genre": "역사 판타지", "idea": "방통이 낙봉파에서 죽지 않는다면",
                        "target_episodes": 300, "must_keep": [], "avoid": []})


# ---------------------------------------------------------------- [+] 경로

def test_append_path():
    doc = {"settings": {"must_keep": ["a"]}}
    assert resolve_append(doc, "settings.must_keep[+]") == "settings.must_keep[1]"
    set_at(doc, "settings.must_keep[+]", "b")
    set_at(doc, "settings.avoid[+]", "c")  # 없는 목록은 만든다
    assert doc["settings"] == {"must_keep": ["a", "b"], "avoid": ["c"]}


def test_author_set_append_locks_real_index(tmp_path):
    s = Store(tmp_path / "t.db")
    pid = s.create({"title": "t", "genre": "g", "idea": "i", "must_keep": ["x"]})
    b = s.author_set(pid, "settings.must_keep[+]", "y")
    assert b["settings"]["must_keep"] == ["x", "y"]
    assert "settings.must_keep[1]" in b["locks"]


# ---------------------------------------------------------------- 완성도

def test_completeness_empty():
    c = g.completeness(fresh())
    assert c["next_stage"] == 1 and c["progress"] == 0
    assert c["episodes"] == [] and c["missing_sheets"] == []
    assert all(st["status"] == "비어 있음" for st in c["stages"])


def test_completeness_pending_status():
    c = g.completeness(fresh(), {1: {"options": [{}]}})
    assert c["stages"][0]["status"] == "제안 대기"


def test_completeness_demo():
    b = demo_bible()
    c = g.completeness(b)
    assert c["next_stage"] is None
    assert len(c["episodes"]) > 0 and c["episodes"][0]["key"] == "ep1-3"
    assert c["episodes"][0]["planned"]  # 1~6화는 7단계 결과로 채워져 있다
    assert 70 <= c["progress"] <= 100


def _without_sheet(b, name):
    cast = b["cast"]
    for k in ("antagonists", "supporting"):
        cast[k] = [x for x in cast.get(k, []) if not x.get("name", "").startswith(name)]
    b["imported"] = None
    return b


def _antagonist_beat(b):
    """15단계 장 중 반동인물 역할에 이름이 나오는 첫 장과 그 이름."""
    names = [x["name"].split()[0] for x in b["cast"]["antagonists"]]
    for i, beat in enumerate(b["structure"]["beats"]):
        for n in names:
            if n in (beat.get("antagonist_role") or "") or n in beat["summary"]:
                return i, n
    pytest.skip("예시에 반동인물이 나오는 장이 없음")


def test_missing_antagonist_sheet_detected():
    b = demo_bible()
    i, name = _antagonist_beat(b)
    # 시트를 지우면 이름은 known_names 에서 빠지므로, 작가 자료에 이름만 남겨 둔다
    b = _without_sheet(b, name)
    b["imported"] = {"characters": [{"name": name}], "facts": []}
    c = g.completeness(b)
    m = next(x for x in c["missing_sheets"] if x["name"] == name)
    assert m["beat"] <= i and m["antagonist"]


def test_episode_focus_puts_antagonist_sheet_first():
    b = demo_bible()
    i, name = _antagonist_beat(b)
    b = _without_sheet(b, name)
    b["imported"] = {"characters": [{"name": name}], "facts": []}
    beat = b["structure"]["beats"][i]
    ep = next(e for e in g.episodes_of(b) if e["start"] >= beat["start_ep"]) if g.episodes_of(b) else None
    focus = f"episode:{ep['start']}-{ep['end']}" if ep and g.beat_of_episode(b, ep["start"]) is not None and g.beat_of_episode(b, ep["start"]) >= i else f"beat:{i}"
    cs = g.candidates(b, {}, focus)
    assert cs[0]["id"] == f"sheet:{name}" and cs[0]["priority"] == 0
    assert "cast.antagonists[+]" in cs[0]["request"]
    turn = g.rule_based(b, {}, focus)
    assert turn.options[0].candidate_id == f"sheet:{name}"


def test_antagonist_first_beat_asks_entrance_first():
    b = demo_bible()
    app = g.first_appearances(b)
    name, a = next((n, x) for n, x in app.items() if x["antagonist"] and g.sheet_path(b, n))
    path = g.sheet_path(b, name)
    cs = g.candidates(b, {}, f"beat:{a['beat']}")
    assert cs[0]["id"] == f"entrance:{name}" and cs[0]["priority"] == 0
    assert f"{path}.first_entrance" in cs[0]["request"]
    g.get_sheet(b, path)["first_entrance"] = {"how": "x"}
    assert f"entrance:{name}" not in [c["id"] for c in g.candidates(b, {}, f"beat:{a['beat']}")]


def test_episode_focus_edit_request():
    b = demo_bible()
    ep = g.episodes_of(b)[-1]
    cs = g.candidates(b, {}, f"episode:{ep['start']}-{ep['end']}", "감녕을 더 많이")
    c = next(x for x in cs if x["id"] == f"episode:{ep['key']}")
    assert c["action"] == "edit" and f"episode_plans.{ep['key']}" in c["request"] and "감녕을 더 많이" in c["request"]


# ---------------------------------------------------------------- 코드 안내

def test_rule_based_empty_has_questions_and_options():
    t = g.rule_based(fresh(), {})
    assert t.options and t.options[0].action == "propose" and t.options[0].stage == 1
    assert {q.path for q in t.questions} == {"settings.must_keep[+]", "settings.avoid[+]"}


def test_rule_based_with_pending_offers_choices():
    pend = {1: {"options": [{"headline": "A안"}, {"headline": "B안"}, {"headline": "C안"}],
                "reports": [[], [{"passed": False}], []], "multi": True}}
    t = g.rule_based(fresh(), pend, user_input="X자 교차로")
    acts = [(o.action, o.option_index) for o in t.options]
    assert ("choose", 0) in acts and ("choose", 1) in acts
    assert 2 <= len(t.options) <= 4


def test_user_input_becomes_keep_and_feedback():
    cs = g.candidates(fresh(), {}, "", "초반에 전선으로 끌려간다")
    keep = next(c for c in cs if c["id"] == "keep")
    assert keep["action"] == "set" and keep["path"] == "settings.must_keep[+]"
    assert next(c for c in cs if c["id"] == "propose:1")["feedback"] == "초반에 전선으로 끌려간다"


# ---------------------------------------------------------------- LLM 출력 검증

def _cands():
    return [{"id": "sheet:채모", "priority": 0, "label": "채모 시트", "why": "w", "action": "edit", "request": "r0"},
            {"id": "propose:4", "priority": 3, "label": "시놉", "why": "w", "action": "propose", "stage": 4, "feedback": ""},
            {"id": "keep", "priority": 5, "label": "남기기", "why": "w", "action": "set", "path": "settings.must_keep[+]", "value": "v"}]


def test_validate_drops_unknown_and_forces_priority_zero():
    out = g._LLMOut(message="시놉시스를 정할 차례입니다.", picks=[
        g._Pick(candidate_id="propose:4", label="시놉 받기", why="다음 단계", feedback="정치극 강조"),
        g._Pick(candidate_id="delete_all", label="??", why="x"),
        g._Pick(candidate_id="custom", label="자유 1", why="x", request="감녕 비중 늘리기"),
        g._Pick(candidate_id="custom", label="자유 2", why="x", request="두 번째는 버림"),
    ], questions=[g.GuideQuestion(question="q", path="settings.must_keep[+]"),
                  g.GuideQuestion(question="q", path="locks[0]")])
    t = g.validate(out, _cands(), "")
    ids = [o.candidate_id for o in t.options]
    assert ids[0] == "sheet:채모"
    assert "delete_all" not in ids and ids.count("custom") == 1
    assert t.options[1].feedback == "정치극 강조"
    assert [q.path for q in t.questions] == ["settings.must_keep[+]"]
    assert "본문" in next(o for o in t.options if o.candidate_id == "custom").request


def test_validate_custom_needs_author_input():
    out = g._LLMOut(message="시놉시스 차례입니다.", picks=[g._Pick(candidate_id="custom", label="직접 입력하기", why="x", request="작가가 입력")])
    t = g.validate(out, _cands(), "", user_input="")
    assert "custom" not in [o.candidate_id for o in t.options]


def test_story_names_from_relations():
    b = fresh()
    b["cast"] = {"protagonist": {"name": "방통 사원", "conflict_with_people": [{"with_name": "채모"}]},
                 "antagonists": [], "supporting": [], "relations": [{"a": "방통", "b": "유종", "kind": "갈등"}]}
    b["structure"] = {"beats": [{"name": "설정", "summary": "유종이 방통을 의심한다", "start_ep": 1, "end_ep": 10,
                                 "antagonist_role": "채모와 유종이 방통을 전선으로 보낸다"}]}
    miss = {m["name"]: m for m in g.completeness(b)["missing_sheets"]}
    assert set(miss) == {"채모", "유종"} and miss["유종"]["antagonist"]


def test_validate_rejects_prose():
    out = g._LLMOut(message='방통이 말했다. "여기서 끝이다."', picks=[g._Pick(candidate_id="propose:4", label="a", why="b")])
    assert g.validate(out, _cands(), "") is None


def test_validate_fills_to_two():
    out = g._LLMOut(message="다음은 시놉시스입니다.", picks=[g._Pick(candidate_id="propose:4", label="a", why="b")])
    t = g.validate(out, _cands(), "")
    assert len(t.options) >= 2


def test_guide_mock_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("PLANNER_MOCK", "1")
    r = g.guide(fresh(), {})
    assert r["turn"]["source"] == "rule" and r["completeness"]["next_stage"] == 1


# ---------------------------------------------------------------- 에피소드 기승전결 검사

def _plan(cut):
    return {"events": [{"no": i, "summary": f"채모가 감녕을 {i}번째로 시험한다", "role_in_subpart": s}
                       for i, s in enumerate("기승전결", 1)],
            "chapters": [{"ep": ep, "scenes": [{"no": 1, "event_no": 1, "stage": "기", "summary": "채모가 방통을 전선에 보낸다"},
                                               {"no": 2, "event_no": 2, "stage": st, "summary": "감녕이 방통의 목에 칼을 겨눈다"}],
                          "cut_point": cut} for ep, st in ((7, "승"), (8, "전"), (9, "결"))]}


def test_check_episode_plan_hook():
    b = demo_bible()
    b["episode_plans"] = {"ep7-9": _plan("감녕이 방통을 배신한다"), "ep10-12": _plan("모든 것이 바뀐다")}
    ok = {v["rule_id"]: v["passed"] for v in g.check_episode_plan(b, "ep7-9")}
    bad = {v["rule_id"]: v["passed"] for v in g.check_episode_plan(b, "ep10-12")}
    assert ok.get("HOOK-1") is True
    assert bad.get("HOOK-1") is False
    assert g.check_episode_plan(b, "ep99-101") == []
    # 짠 에피소드는 완성도에 잡힌다
    assert next(e for e in g.completeness(b)["episodes"] if e["key"] == "ep7-9")["planned"]


# ---------------------------------------------------------------- 엔드포인트 (키 없음)

def test_guide_endpoint_without_key(tmp_path, monkeypatch):
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "PLANNER_MOCK"):
        monkeypatch.delenv(k, raising=False)
    import app.main as m
    monkeypatch.setattr(m, "store", Store(tmp_path / "t.db"))
    pid = m.create(m.ProjectSettings(title="가제", genre="역사", idea="방통이 살아남는다"))["id"]
    r = m.project_guide(pid, m.GuideIn(), None, None)
    assert r["turn"]["source"] == "rule" and r["turn"]["options"][0]["action"] == "propose"
    m.bible_set(pid, m.SetIn(path="settings.must_keep[+]", value="감녕이 나온다"))
    r = m.project_guide(pid, m.GuideIn(user_input="정치극으로"), None, None)
    assert any(o["candidate_id"] == "keep" for o in r["turn"]["options"]) or r["turn"]["options"][0]["feedback"] == "정치극으로"
    assert m.store.load(pid)["settings"]["must_keep"] == ["감녕이 나온다"]


def test_demo_session_shape():
    p = ROOT / "examples" / "demo_session.json"
    if not p.exists():
        pytest.skip("예시 대화 미기록")
    d = json.loads(p.read_text(encoding="utf-8"))
    assert d["events"] and d["events"][0]["kind"] == "start"
    for e in d["events"]:
        if e["kind"] == "guide":
            # 후보가 하나뿐인 때(기록 당시)는 1개도 허용. 동작이 붙어 있어야 한다
            assert 1 <= len(e["turn"]["options"]) <= 4
            assert all(o["action"] in ("propose", "choose", "edit", "set") for o in e["turn"]["options"])
