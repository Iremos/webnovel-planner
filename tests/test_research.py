"""논문 반영 부분 테스트: Verbalized Sampling(1·2단계), 결함 주입 평가, ARC-1. 키 없이 돈다."""
import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import eval_vs  # noqa: E402
import inject_flaws as fl  # noqa: E402
from planner import agent  # noqa: E402
from planner.rules import RULES_BY_ID, rules_for  # noqa: E402
from planner.schemas import STAGES, VS_POOL, LoglineOption, SellingPoint  # noqa: E402


# ---------------------------------------------------------------- ARC-1

def test_arc1_registered():
    r = RULES_BY_ID["ARC-1"]
    assert r.check == "llm" and r.severity == "fail" and r.stages == (4, 5)
    assert "ARC-1" in {c.id for c in rules_for(5, "llm")}


# ---------------------------------------------------------------- Verbalized Sampling

def test_prob_field_and_pools():
    assert SellingPoint.model_fields["prob"].default == 0.0
    assert LoglineOption.model_fields["prob"].default == 0.0
    assert "vs_schema" in STAGES[1] and "vs_schema" in STAGES[2] and "vs_schema" not in STAGES[3]
    assert VS_POOL == 5


def test_vs_enabled(monkeypatch):
    monkeypatch.delenv("PLANNER_MOCK", raising=False)
    monkeypatch.delenv("PLANNER_VS", raising=False)
    assert agent.vs_enabled(1, True) and not agent.vs_enabled(3, True) and not agent.vs_enabled(1, None)
    monkeypatch.setenv("PLANNER_VS", "1")
    assert agent.vs_enabled(2) and not agent.vs_enabled(2, False)
    monkeypatch.setenv("PLANNER_MOCK", "1")
    assert not agent.vs_enabled(1, True)  # 목 모드는 저장된 3안 응답을 쓰므로 끈다


def _rep(fail=False, warn=False):
    return [{"rule_id": "LOG-1", "passed": not fail, "severity": "fail"},
            {"rule_id": "BEAT-1", "passed": not warn, "severity": "warn"}]


def test_pick_tail_prefers_low_prob_passing():
    opts = [{"prob": p} for p in (0.40, 0.05, 0.20, 0.10, 0.25)]
    reps = [_rep(), _rep(fail=True), _rep(), _rep(warn=True), _rep()]
    # 1번(확률 0.05)은 치명 실패라 빠지고, 경고만 있는 3번은 통과로 본다
    assert agent.pick_tail(opts, reps) == [3, 2, 4]


def test_pick_tail_fills_with_least_failing():
    opts = [{"prob": p} for p in (0.5, 0.2, 0.1, 0.1, 0.1)]
    reps = [_rep(), _rep(fail=True), _rep(fail=True) + _rep(fail=True), _rep(fail=True), _rep(fail=True)]
    out = agent.pick_tail(opts, reps)
    assert out[0] == 0 and len(out) == 3 and 2 not in out


def test_propose_mock_ignores_vs(monkeypatch):
    monkeypatch.setenv("PLANNER_MOCK", "1")
    from planner.bible import empty_bible
    b = empty_bible({"title": "t", "genre": "g", "idea": "i", "target_episodes": 300, "must_keep": [], "avoid": []})
    out = agent.propose(b, 1, vs=True)
    assert out["vs"] is False and out["vs_pool"] is None and len(out["options"]) == 3


def test_similarity_helpers():
    assert eval_vs.cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert eval_vs.mean_pairwise([[1, 0], [0, 1], [1, 0]]) == pytest.approx(1 / 3)
    t = eval_vs.option_text(2, {"logline": "L", "full_plot": "P", "why": "근거", "prob": 0.3})
    assert "근거" not in t and "0.3" not in t


# ---------------------------------------------------------------- 결함 주입

@pytest.fixture(scope="module")
def bible():
    return fl.load_bible()


def test_flaws_cover_types(bible):
    assert len(fl.FLAWS) == 15 and len({f["id"] for f in fl.FLAWS}) == 15
    for t in fl.TYPES:
        assert sum(f["type"] == t for f in fl.FLAWS) == 3


def test_each_flaw_changes_only_its_copy(bible):
    before = copy.deepcopy(bible)
    for f in fl.FLAWS:
        b = fl.inject(bible, f)
        assert b != bible
        assert fl.stage_of(f) in fl.CHECK_STAGES
    assert bible == before  # 대조본(원본)은 그대로


def test_code_rules_on_clean_and_flawed(bible):
    assert fl.alarms(fl.check(bible, use_llm=False)) == []  # 대조본: 코드 규칙 경보 없음
    by = {f["id"]: f for f in fl.FLAWS}
    lock = fl.alarms(fl.check(fl.inject(bible, by["LOCK-A"]), use_llm=False))
    assert {v["rule_id"] for v in lock} == {"LOCK-1"} and fl.located(by["LOCK-A"], lock)
    order = fl.alarms(fl.check(fl.inject(bible, by["ORD-1"]), use_llm=False))
    assert "BEAT-1" in {v["rule_id"] for v in order}


def test_evaluate_code_only_table(bible):
    res = fl.evaluate(bible, use_llm=False, clean_runs=1, workers=2)
    assert res["detectors"]["any"]["detected"] >= 2 and res["detectors"]["any"]["false_positive"] == 0
    t = fl.tables(res)
    assert "| 나이 |" in t and "오탐률" in t
